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
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any, Protocol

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
    VoucherLocked,
    VoucherMacMismatch,
    VoucherNotFound,
    VoucherRouterUnavailable,
    VoucherSwitchRequired,
    VoucherVoided,
)
from app.vouchers.domain.ports.coa_sender import CoaSenderPort
from app.vouchers.domain.repositories.voucher_repository import VoucherRepository
from app.vouchers.domain.services.provisioning_call import call_provision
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
        remaining_bytes: int | None = None,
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


class LiveSessionReader(Protocol):
    def read(
        self,
        branch_id: int,
        username: str | None = None,
        mac_address: str | None = None,
    ) -> Any: ...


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
        live_sessions: LiveSessionReader | None = None,
        live_reader: LiveSessionReader | None = None,
        lock_ttl_seconds: int = 120,
        switch_cooldown_seconds: int = 300,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._repository = repository
        self._provisioner = provisioner
        self._coa_sender = coa_sender
        self._coa_verifier = coa_verifier
        self._branches = branches
        self._trial_verifier = trial_verifier
        self._router_binding = router_binding
        self._live_sessions = live_sessions or live_reader
        self._lock_ttl_seconds = max(1, lock_ttl_seconds)
        self._switch_cooldown_seconds = max(0, int(switch_cooldown_seconds))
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
        # Hard expiry is the package duration from activation - one clock for
        # paid and free vouchers alike (2 hours = 2 hours, 24 days = 24 days).
        expires_at = voucher.expiry_from(activated_at)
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
            call_provision(
                self._provisioner,
                voucher=voucher,
                mac=mac,
                expires_at=expires_at,
                remaining_bytes=self._remaining_bytes(voucher),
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
        self._upsert_binding(
            voucher_id=voucher_id,
            branch_id=voucher.branch_id,
            mac=mac,
            at=activated_at,
            bound_at=activated_at,
        )
        self._sync_radius_binding_macs(
            voucher, [mac.value]
        )
        return activated

    def _stale_before(self, now: datetime) -> datetime:
        return now - timedelta(seconds=self._lock_ttl_seconds)

    # --------------------------------------------------------- gatekeeper ---
    def _resolve_existing(self, code: VoucherCode, mac: MacAddress) -> Voucher:
        """Decide what a non-claimable code means for this device.

        UNUSED/LOCKED   -> MAC mismatch is a hard 400.
        USED + same MAC -> already authorized; let the session continue.
        USED + new MAC  -> bind below capacity, otherwise ask for an explicit
                           switch (normal redeem never auto-kicks a device).
        """
        existing = self._repository.get_by_code(code.value)
        if existing is None:
            raise VoucherNotFound()

        if existing.status is VoucherStatus.VOID:
            raise VoucherVoided()

        if existing.status is VoucherStatus.EXPIRED:
            raise VoucherExpired(existing.expires_at)

        if existing.status in (VoucherStatus.USED, VoucherStatus.IN_USE):
            return self._reuse_or_rebind(existing, mac)

        if (
            existing.active_mac is not None
            and existing.active_mac.value != mac.value
        ):
            raise VoucherMacMismatch()
        raise VoucherLocked()

    def _reuse_or_rebind(self, voucher: Voucher, mac: MacAddress) -> Voucher:
        """Allow a USED code again until its original hard expiry.

        Router state is authoritative when a live reader is available:
        stale bindings are released, active MACs are reconciled, and capacity
        is evaluated against the live plan limit. At capacity an explicit
        switch is required - this path never kicks an existing device.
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
        remaining_bytes = self._remaining_bytes(voucher)
        if remaining_bytes is not None and remaining_bytes <= 0:
            raise VoucherExpired(voucher.expires_at)

        bindings_before = self._list_bindings(voucher.id)
        active_macs = self._resolve_active_macs(voucher, now)
        if self._live_sessions is not None:
            before_macs = set(_binding_macs(bindings_before))
            after_macs = set(active_macs)
            if before_macs - after_macs:
                # Router proved stale devices absent: remove their RADIUS
                # Calling-Station-Id checks as part of reconciliation.
                self._sync_radius_binding_macs(voucher, active_macs)
        if mac.value in active_macs:
            # Same device reconnecting: refresh the RADIUS rows, keep the window.
            self._upsert_binding(
                voucher_id=voucher.id,
                branch_id=voucher.branch_id,
                mac=mac,
                at=now,
                seen_at=now,
            )
            self._reprovision(
                voucher,
                mac,
                expires_at,
                session_timeout_seconds=remaining,
                remaining_bytes=remaining_bytes,
            )
            self._sync_radius_binding_macs(voucher, [mac.value, *active_macs])
            self._bind_router(
                branch_id=voucher.branch_id,
                mac_address=mac.value,
                voucher_code=voucher.code.value,
                max_devices=voucher.max_devices,
                rate_limit=voucher.rate_limit,
                username=voucher.hidden_username,
            )
            return voucher

        max_devices = max(1, int(voucher.max_devices or 1))
        if len(active_macs) >= max_devices:
            raise VoucherSwitchRequired(
                max_devices=max_devices,
                active_devices=len(active_macs),
                cooldown_seconds=self._remaining_cooldown(voucher, now),
            )

        # Below capacity: add this verified device without disturbing others.
        self._upsert_binding(
            voucher_id=voucher.id,
            branch_id=voucher.branch_id,
            mac=mac,
            at=now,
            seen_at=now,
        )
        self._reprovision(
            voucher,
            mac,
            expires_at,
            session_timeout_seconds=remaining,
            remaining_bytes=remaining_bytes,
        )
        all_macs = [mac.value, *active_macs]
        self._sync_radius_binding_macs(voucher, all_macs)
        self._bind_router(
            branch_id=voucher.branch_id,
            mac_address=mac.value,
            voucher_code=voucher.code.value,
            max_devices=voucher.max_devices,
            rate_limit=voucher.rate_limit,
            username=voucher.hidden_username,
        )
        if voucher.active_mac is None:
            rebind = getattr(self._repository, "rebind_active_mac", None)
            if callable(rebind):
                return rebind(voucher.id, active_mac=mac.value, at=now)
        return voucher

    def _resolve_active_macs(self, voucher: Voucher, now: datetime) -> list[str]:
        """Reconciled router MACs, falling back to DB bindings/legacy alias."""
        if voucher.id is None:
            return []
        if self._live_sessions is not None:
            try:
                snapshot = self._live_sessions.read(
                    branch_id=voucher.branch_id,
                    username=voucher.hidden_username,
                    mac_address=voucher.active_mac.value
                    if voucher.active_mac is not None
                    else None,
                )
            except TypeError:
                try:
                    snapshot = self._live_sessions.read(
                        voucher.branch_id, voucher.hidden_username
                    )
                except Exception as exc:  # noqa: BLE001
                    raise VoucherRouterUnavailable() from exc
            except Exception as exc:  # noqa: BLE001
                raise VoucherRouterUnavailable() from exc
            reachable, raw_sessions = _snapshot_sessions(
                snapshot,
                fallback_mac=voucher.active_mac.value
                if voucher.active_mac is not None
                else None,
            )
            if not reachable:
                raise VoucherRouterUnavailable()
            reconcile = getattr(self._repository, "reconcile_bindings", None)
            if callable(reconcile):
                bindings = reconcile(
                    voucher.id,
                    branch_id=voucher.branch_id,
                    live_sessions=raw_sessions,
                    at=now,
                )
                return _binding_macs(bindings)
            return _live_macs(raw_sessions)

        bindings = self._list_bindings(voucher.id)
        if bindings:
            return _binding_macs(bindings)
        return [voucher.active_mac.value] if voucher.active_mac else []

    def _list_bindings(self, voucher_id: int) -> list[Any]:
        list_bindings = getattr(self._repository, "list_active_bindings", None)
        if not callable(list_bindings):
            return []
        try:
            return list(list_bindings(voucher_id) or [])
        except Exception:  # noqa: BLE001 - legacy/fake repositories
            logger.debug("No binding list available for voucher %s", voucher_id)
            return []

    def _upsert_binding(
        self,
        *,
        voucher_id: int,
        branch_id: int,
        mac: MacAddress,
        at: datetime,
        bound_at: datetime | None = None,
        seen_at: datetime | None = None,
    ) -> None:
        upsert = getattr(self._repository, "upsert_active_binding", None)
        if not callable(upsert):
            return
        upsert(
            voucher_id=voucher_id,
            branch_id=branch_id,
            mac_address=mac.value,
            at=at,
            bound_at=bound_at,
            seen_at=seen_at,
        )

    def _sync_radius_binding_macs(
        self, voucher: Voucher, mac_addresses: Sequence[str]
    ) -> None:
        sync = getattr(self._provisioner, "sync_binding_macs", None)
        if not callable(sync):
            return
        unique: list[str] = []
        for value in mac_addresses:
            normalised = str(value or "").strip().upper()
            if normalised and normalised not in unique:
                unique.append(normalised)
        try:
            sync(username=voucher.hidden_username, mac_addresses=unique)
        except Exception:  # noqa: BLE001 - provisioning callers map failures
            logger.warning(
                "Could not sync Calling-Station-Id rows for %s",
                voucher.code.masked,
                exc_info=True,
            )

    def _remaining_cooldown(self, voucher: Voucher, now: datetime) -> int:
        last = getattr(voucher, "last_switched_at", None)
        if last is None or self._switch_cooldown_seconds <= 0:
            return 0
        elapsed = (now - last).total_seconds()
        remaining = int(self._switch_cooldown_seconds - elapsed + 0.999)
        return max(0, min(self._switch_cooldown_seconds, remaining))

    @staticmethod
    def _expires_at(voucher: Voucher, now: datetime) -> datetime:
        """The hard deadline; derived from duration for legacy rows."""
        if voucher.expires_at is not None:
            return voucher.expires_at
        start = voucher.used_at or now
        return voucher.expiry_from(start)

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

    def _remaining_bytes(self, voucher: Voucher) -> int | None:
        """Remaining byte allowance (None for unlimited plans).

        A reconnect/reprovision must advertise the bytes still owed to the
        customer, never the full plan cap again.
        """
        cap = voucher.data_limit_bytes
        if cap is None:
            return None
        reader = getattr(self._repository, "used_data_bytes", None)
        used = 0
        if callable(reader):
            try:
                used = max(0, int(reader(voucher.hidden_username) or 0))
            except Exception:  # noqa: BLE001 - fall back to zero used
                logger.warning(
                    "Could not read radacct byte usage for %s",
                    voucher.code.masked,
                    exc_info=True,
                )
                used = 0
        return max(0, cap - used)

    def _reprovision(
        self,
        voucher: Voucher,
        mac: MacAddress,
        expires_at: datetime,
        *,
        session_timeout_seconds: int | None = None,
        remaining_bytes: int | None = None,
    ) -> None:
        """Write the RADIUS rows again without touching the voucher window."""
        try:
            call_provision(
                self._provisioner,
                voucher=voucher,
                mac=mac,
                expires_at=expires_at,
                session_timeout_seconds=session_timeout_seconds,
                remaining_bytes=remaining_bytes,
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
        self,
        *,
        branch_id: int,
        mac_address: str,
        voucher_code: str,
        remove_data_cap: bool = False,
    ) -> None:
        if self._router_binding is None:
            return
        try:
            self._router_binding.unbind(
                branch_id=branch_id,
                mac_address=mac_address,
                voucher_code=voucher_code,
                remove_data_cap=remove_data_cap,
            )
        except Exception:  # noqa: BLE001
            logger.warning(
                "RouterOS unbind failed for voucher %s", voucher_code, exc_info=True
            )


def _snapshot_sessions(
    snapshot: Any, *, fallback_mac: str | None = None
) -> tuple[bool, list[Any]]:
    if isinstance(snapshot, dict):
        reachable = bool(
            snapshot.get("reachable")
            if "reachable" in snapshot
            else snapshot.get("active", False)
        )
        sessions = snapshot.get("sessions")
        if sessions is None:
            sessions = snapshot.get("active_sessions")
        if sessions is None and snapshot.get("active") and fallback_mac:
            sessions = [{"mac_address": fallback_mac}]
        return reachable, list(sessions or [])
    reachable = bool(getattr(snapshot, "reachable", False))
    sessions = getattr(snapshot, "sessions", None)
    if sessions is None:
        sessions = getattr(snapshot, "active_sessions", None)
    if sessions is None and getattr(snapshot, "active", False) and fallback_mac:
        sessions = [{"mac_address": fallback_mac}]
    return reachable, list(sessions or [])


def _item_mac(item: Any) -> str | None:
    if isinstance(item, dict):
        raw = item.get("mac_address") or item.get("mac")
    else:
        raw = getattr(item, "mac_address", None) or getattr(item, "mac", None)
    if not raw:
        return None
    try:
        return MacAddress.coerce(raw).value
    except Exception:  # noqa: BLE001
        return str(raw).strip().replace("-", ":").upper()


def _binding_macs(bindings: Sequence[Any] | None) -> list[str]:
    ordered: list[str] = []
    for binding in bindings or ():
        mac = _item_mac(binding)
        if mac and mac not in ordered:
            ordered.append(mac)
    return ordered


def _live_macs(sessions: Sequence[Any] | None) -> list[str]:
    return _binding_macs(sessions)
