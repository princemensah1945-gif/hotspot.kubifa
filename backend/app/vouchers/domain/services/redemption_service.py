"""RedemptionService: the UNUSED -> LOCKED -> USED state machine.

Concurrency contract:
  * claiming is a single atomic UPDATE (`WHERE status = 'UNUSED'`) or a
    `SELECT ... FOR UPDATE SKIP LOCKED`, so two requests can never own the
    same voucher;
  * a LOCKED row older than `lock_ttl_seconds` may be reclaimed, which
    recovers from a process crash between lock and provision;
  * if provisioning fails, LOCKED is reverted to UNUSED so the customer can
    retry with the same code.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Protocol

from app.branches.domain.repositories.branch_repository import BranchRepository
from app.shared.clock import utcnow
from app.vouchers.domain.entities.voucher import Voucher, VoucherStatus
from app.vouchers.domain.exceptions import (
    NoVoucherAvailable,
    ProvisioningFailed,
    VoucherExpired,
    VoucherInUse,
    VoucherLocked,
    VoucherMacMismatch,
    VoucherNotFound,
    VoucherVoided,
)
from app.vouchers.domain.ports.coa_sender import CoaSenderPort
from app.vouchers.domain.repositories.voucher_repository import VoucherRepository
from app.vouchers.domain.value_objects.mac_address import MacAddress
from app.vouchers.domain.value_objects.voucher_code import VoucherCode

logger = logging.getLogger(__name__)


class NetworkProvisioner(Protocol):
    """Port implemented by the FreeRADIUS adapter."""

    def provision(
        self, *, voucher: Voucher, mac: MacAddress, expires_at: datetime
    ) -> None: ...


class RedemptionService:
    def __init__(
        self,
        repository: VoucherRepository,
        provisioner: NetworkProvisioner,
        *,
        coa_sender: CoaSenderPort | None = None,
        branches: BranchRepository | None = None,
        lock_ttl_seconds: int = 120,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._repository = repository
        self._provisioner = provisioner
        self._coa_sender = coa_sender
        self._branches = branches
        self._lock_ttl_seconds = max(1, lock_ttl_seconds)
        self._clock = clock

    # --------------------------------------------------------------- entry --
    def redeem(self, *, code: VoucherCode | str, mac: MacAddress | str) -> Voucher:
        """Manual redemption of a specific voucher code."""
        voucher_code = code if isinstance(code, VoucherCode) else VoucherCode(code)
        mac_address = MacAddress.coerce(mac)
        now = self._clock()

        claimed = self._repository.claim_by_code(
            code=voucher_code.value,
            mac_address=mac_address.value,
            locked_at=now,
            stale_before=self._stale_before(now),
        )
        if claimed is not None:
            return self._activate(claimed, mac_address)

        return self._resolve_existing(voucher_code, mac_address)

    def redeem_available(self, *, plan_id: int, mac: MacAddress | str) -> Voucher:
        """Webhook path: claim any UNUSED voucher for a paid plan."""
        mac_address = MacAddress.coerce(mac)
        now = self._clock()

        claimed = self._repository.claim_next_unused(
            plan_id=plan_id,
            mac_address=mac_address.value,
            locked_at=now,
            stale_before=self._stale_before(now),
        )
        if claimed is None:
            raise NoVoucherAvailable()

        return self._activate(claimed, mac_address)

    # ------------------------------------------------------------ internals --
    def _activate(self, voucher: Voucher, mac: MacAddress) -> Voucher:
        if voucher.id is None:  # pragma: no cover - claimed rows always have an id
            raise VoucherNotFound()
        voucher_id = voucher.id

        activated_at = self._clock()
        expires_at = voucher.expiry_from(activated_at)
        try:
            self._provisioner.provision(
                voucher=voucher, mac=mac, expires_at=expires_at
            )
        except Exception as exc:
            # Provisioning is the risky step: release the claim so the code
            # can be retried instead of being stranded in LOCKED.
            self._repository.release_lock(voucher_id)
            logger.exception(
                "RADIUS provisioning failed for voucher %s", voucher.code.masked
            )
            raise ProvisioningFailed() from exc

        return self._repository.mark_used(
            voucher_id,
            activated_at=activated_at,
            expires_at=expires_at,
        )

    def _stale_before(self, now: datetime) -> datetime:
        return now - timedelta(seconds=self._lock_ttl_seconds)

    # --------------------------------------------------------- gatekeeper ---
    def _resolve_existing(self, code: VoucherCode, mac: MacAddress) -> Voucher:
        """Decide what a non-claimable code means for this device.

        UNUSED/LOCKED  -> MAC mismatch is a hard 400.
        USED + same MAC -> already authorized; let the session continue.
        USED + new MAC  -> kick the stale session via CoA, then rebind.
        """
        existing = self._repository.get_by_code(code.value)
        if existing is None:
            raise VoucherNotFound()

        if existing.status is VoucherStatus.VOID:
            raise VoucherVoided()

        if existing.status is VoucherStatus.USED:
            return self._reuse_or_rebind(existing, mac)

        if (
            existing.active_mac is not None
            and existing.active_mac.value != mac.value
        ):
            raise VoucherMacMismatch()
        raise VoucherLocked()

    def _reuse_or_rebind(self, voucher: Voucher, mac: MacAddress) -> Voucher:
        """A USED code entered again: allow it until its own `expires_at`.

        Re-entering the code is not a new purchase - the paid window belongs to
        the FIRST activation (6 days bought once must not restart or shrink).
        Until that window closes the device must get back online even if its
        RADIUS row was cleaned up, so the same MAC is re-provisioned with the
        ORIGINAL expiry. After it closes the only honest answer is
        `VoucherExpired`.
        """
        now = self._clock()
        expires_at = self._expires_at(voucher, now)
        if expires_at <= now:
            raise VoucherExpired(voucher.expires_at)

        if voucher.id is None:  # pragma: no cover - persisted rows always have ids
            raise VoucherNotFound()

        if voucher.active_mac is not None and voucher.active_mac.value == mac.value:
            # Same device reconnecting: refresh the RADIUS rows, keep the window.
            self._reprovision(voucher, mac, expires_at)
            return voucher

        device_ip = self._device_ip(voucher.branch_id)
        kicked = bool(
            self._coa_sender
            and device_ip
            and self._coa_sender.disconnect(
                username=voucher.hidden_username, device_ip=device_ip
            )
        )
        if not kicked:
            # The old session still owns the voucher (sharing attempt) or the
            # NAS is unreachable, so we must not hand out a second session.
            raise VoucherInUse()

        self._reprovision(voucher, mac, expires_at)
        return self._repository.rebind_active_mac(
            voucher.id, active_mac=mac.value, at=now
        )

    @staticmethod
    def _expires_at(voucher: Voucher, now: datetime) -> datetime:
        """The end of the paid window; derived for legacy rows without one."""
        if voucher.expires_at is not None:
            return voucher.expires_at
        return voucher.expiry_from(voucher.used_at or now)

    def _reprovision(
        self, voucher: Voucher, mac: MacAddress, expires_at: datetime
    ) -> None:
        """Write the RADIUS rows again without touching the voucher window."""
        try:
            self._provisioner.provision(
                voucher=voucher, mac=mac, expires_at=expires_at
            )
        except Exception as exc:
            logger.exception(
                "RADIUS re-provisioning failed for voucher %s",
                voucher.code.masked,
            )
            raise ProvisioningFailed() from exc

    def _device_ip(self, branch_id: int) -> str | None:
        if self._branches is None:
            return None
        branch = self._branches.get(branch_id)
        return branch.device_ip if branch is not None else None
