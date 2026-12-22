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
from app.vouchers.domain.entities.voucher import PlanType, Voucher, VoucherStatus
from app.vouchers.domain.exceptions import (
    NoVoucherAvailable,
    ProvisioningFailed,
    TrialAlreadyClaimed,
    TrialDeviceNotVerified,
    TrialPhoneNotVerified,
    TrialPhoneRequired,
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
from app.vouchers.domain.value_objects.phone import normalise_phone_e164
from app.vouchers.domain.value_objects.voucher_code import VoucherCode

logger = logging.getLogger(__name__)


class NetworkProvisioner(Protocol):
    """Port implemented by the FreeRADIUS adapter."""

    def provision(
        self,
        *,
        voucher: Voucher,
        mac: MacAddress,
        expires_at: datetime,
        session_timeout_seconds: int | None = None,
    ) -> None: ...


class TrialDeviceVerifier(Protocol):
    def verify(self, *, branch_id: int, mac: MacAddress) -> bool: ...


class RouterBinding(Protocol):
    def bind(
        self,
        *,
        branch_id: int,
        mac_address: str,
        voucher_code: str,
        max_devices: int | None = None,
        rate_limit: str | None = None,
        username: str | None = None,
        client_ip: str | None = None,
    ) -> bool: ...

    def unbind(
        self,
        *,
        branch_id: int,
        mac_address: str,
        voucher_code: str,
        **kwargs: object,
    ) -> bool: ...


class CoaVerifier(Protocol):
    def verify_disconnect(
        self,
        *,
        branch_id: int,
        username: str,
        device_ip: str | None = None,
        mac_address: str | None = None,
    ) -> bool: ...


class RedemptionService:
    def __init__(
        self,
        repository: VoucherRepository,
        provisioner: NetworkProvisioner,
        *,
        coa_sender: CoaSenderPort | None = None,
        coa_verifier: CoaVerifier | None = None,
        branches: BranchRepository | None = None,
        trial_verifier: TrialDeviceVerifier | None = None,
        router_binding: RouterBinding | None = None,
        lock_ttl_seconds: int = 120,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._repository = repository
        self._provisioner = provisioner
        self._coa_sender = coa_sender
        self._coa_verifier = coa_verifier
        self._branches = branches
        self._trial_verifier = trial_verifier
        self._router_binding = router_binding
        self._lock_ttl_seconds = max(1, lock_ttl_seconds)
        self._clock = clock

    # --------------------------------------------------------------- entry --
    def redeem(
        self, *, code: VoucherCode | str, mac: MacAddress | str, phone: str | None = None
    ) -> Voucher:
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
            return self._activate(claimed, mac_address, phone=phone)

        return self._resolve_existing(voucher_code, mac_address)

    def redeem_available(
        self, *, plan_id: int, mac: MacAddress | str, phone: str | None = None
    ) -> Voucher:
        """Webhook/purchase path: claim any UNUSED voucher for a plan."""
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

        return self._activate(claimed, mac_address, phone=phone)

    # ------------------------------------------------------------ internals --
    def _activate(
        self, voucher: Voucher, mac: MacAddress, *, phone: str | None = None
    ) -> Voucher:
        if voucher.id is None:  # pragma: no cover - claimed rows always have an id
            raise VoucherNotFound()
        voucher_id = voucher.id

        activated_at = self._clock()
        if voucher.plan_type is PlanType.FREE_TRIAL:
            # Trials keep their short duration-based window.
            expires_at = voucher.expiry_from(activated_at)
        else:
            # Paid vouchers get a hard calendar deadline; usage allowance is
            # enforced separately by Session-Timeout / accounting.
            expires_at = voucher.hard_expiry_from(activated_at)
        trial_phone: str | None = None
        if voucher.plan_type is PlanType.FREE_TRIAL:
            if not phone:
                self._repository.release_lock(voucher_id)
                raise TrialPhoneRequired()
            trial_phone = normalise_phone_e164(phone)
            if not self._repository.phone_is_verified(
                phone=trial_phone,
                plan_id=voucher.plan_id,
                branch_id=voucher.branch_id,
                now=activated_at,
            ):
                self._repository.release_lock(voucher_id)
                raise TrialPhoneNotVerified()
            if self._trial_verifier is not None and not self._trial_verifier.verify(
                branch_id=voucher.branch_id, mac=mac
            ):
                self._repository.release_lock(voucher_id)
                raise TrialDeviceNotVerified()
            try:
                self._repository.reserve_trial_claim(
                    plan_id=voucher.plan_id,
                    branch_id=voucher.branch_id,
                    voucher_id=voucher_id,
                    mac_address=mac.value,
                    phone=trial_phone,
                    claimed_at=activated_at,
                    trial_expires_at=expires_at,
                    after_trial_policy=voucher.after_trial_policy,
                )
            except TrialAlreadyClaimed:
                self._repository.release_lock(voucher_id)
                raise

        try:
            self._provisioner.provision(
                voucher=voucher, mac=mac, expires_at=expires_at
            )
        except Exception as exc:
            if voucher.plan_type is PlanType.FREE_TRIAL:
                self._repository.release_trial_claim(voucher_id=voucher_id)
            self._repository.release_lock(voucher_id)
            logger.exception(
                "RADIUS provisioning failed for voucher %s", voucher.code.masked
            )
            raise ProvisioningFailed() from exc

        self._bind_router(
            branch_id=voucher.branch_id,
            mac_address=mac.value,
            voucher_code=voucher.code.value,
            max_devices=voucher.max_devices,
            rate_limit=voucher.rate_limit,
            username=voucher.hidden_username,
        )
        activated = self._repository.mark_used(
            voucher_id,
            activated_at=activated_at,
            expires_at=expires_at,
            trial_expires_at=expires_at
            if voucher.plan_type is PlanType.FREE_TRIAL
            else None,
        )
        return activated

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

        # Usage allowance is consumed only while connected: give the router
        # the remaining accounted time (not the full duration) on reconnect.
        remaining = self._remaining_seconds(voucher)
        if remaining <= 0:
            raise VoucherExpired(voucher.expires_at)

        if voucher.active_mac is not None and voucher.active_mac.value == mac.value:
            # Same device reconnecting: refresh the RADIUS rows, keep the window.
            self._reprovision(
                voucher,
                mac,
                expires_at,
                session_timeout_seconds=remaining,
            )
            self._bind_router(
                branch_id=voucher.branch_id,
                mac_address=mac.value,
                voucher_code=voucher.code.value,
                max_devices=voucher.max_devices,
                rate_limit=voucher.rate_limit,
                username=voucher.hidden_username,
            )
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
        if self._coa_verifier is not None and not self._coa_verifier.verify_disconnect(
            branch_id=voucher.branch_id,
            username=voucher.hidden_username,
            device_ip=device_ip,
            mac_address=voucher.active_mac.value,
        ):
            logger.warning(
                "CoA Disconnect not reflected in live router state for %s; "
                "leaving voucher bound to %s",
                voucher.code.masked,
                voucher.active_mac.value,
            )
            raise VoucherInUse()

        self._unbind_router(
            branch_id=voucher.branch_id,
            mac_address=voucher.active_mac.value,
            voucher_code=voucher.code.value,
        )
        self._reprovision(
            voucher,
            mac,
            expires_at,
            session_timeout_seconds=remaining,
        )
        self._bind_router(
            branch_id=voucher.branch_id,
            mac_address=mac.value,
            voucher_code=voucher.code.value,
            max_devices=voucher.max_devices,
            rate_limit=voucher.rate_limit,
            username=voucher.hidden_username,
        )
        return self._repository.rebind_active_mac(
            voucher.id, active_mac=mac.value, at=now
        )

    @staticmethod
    def _expires_at(voucher: Voucher, now: datetime) -> datetime:
        """The hard deadline; derived for legacy rows without one."""
        if voucher.expires_at is not None:
            return voucher.expires_at
        start = voucher.used_at or now
        if voucher.plan_type is PlanType.FREE_TRIAL:
            return voucher.expiry_from(start)
        return voucher.hard_expiry_from(start)

    def _remaining_seconds(self, voucher: Voucher) -> int:
        """Usage allowance minus accounted session time (only connected time counts)."""
        reader = getattr(self._repository, "used_session_seconds", None)
        used = 0
        if callable(reader):
            try:
                used = max(0, int(reader(voucher.hidden_username) or 0))
            except Exception:  # noqa: BLE001 - fall back to full allowance
                logger.warning(
                    "Could not read radacct usage for %s",
                    voucher.code.masked,
                    exc_info=True,
                )
                used = 0
        return max(0, voucher.duration_seconds - used)

    def _reprovision(
        self,
        voucher: Voucher,
        mac: MacAddress,
        expires_at: datetime,
        *,
        session_timeout_seconds: int | None = None,
    ) -> None:
        """Write the RADIUS rows again without touching the voucher window."""
        try:
            self._provisioner.provision(
                voucher=voucher,
                mac=mac,
                expires_at=expires_at,
                session_timeout_seconds=session_timeout_seconds,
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

    def _bind_router(
        self,
        *,
        branch_id: int,
        mac_address: str,
        voucher_code: str,
        max_devices: int | None = None,
        rate_limit: str | None = None,
        username: str | None = None,
        client_ip: str | None = None,
    ) -> None:
        if self._router_binding is None:
            return
        try:
            self._router_binding.bind(
                branch_id=branch_id,
                mac_address=mac_address,
                voucher_code=voucher_code,
                max_devices=max_devices,
                rate_limit=rate_limit,
                username=username,
                client_ip=client_ip,
            )
        except Exception:  # noqa: BLE001 - router hint never blocks RADIUS
            logger.warning(
                "RouterOS binding failed for voucher %s", voucher_code, exc_info=True
            )

    def _unbind_router(
        self, *, branch_id: int, mac_address: str, voucher_code: str
    ) -> None:
        if self._router_binding is None:
            return
        try:
            self._router_binding.unbind(
                branch_id=branch_id,
                mac_address=mac_address,
                voucher_code=voucher_code,
            )
        except Exception:  # noqa: BLE001
            logger.warning(
                "RouterOS unbind failed for voucher %s", voucher_code, exc_info=True
            )
