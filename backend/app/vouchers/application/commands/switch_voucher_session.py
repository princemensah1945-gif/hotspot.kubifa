"""Explicit multi-device voucher switch with router-authoritative verification.

Normal redemption never kicks another live device. When a voucher is at its
device capacity, the portal asks the customer to confirm a switch; this use
case resolves the NAS from live/accounting state, verifies the requesting MAC,
reconciles DB bindings, kicks only the oldest excess device(s) using CoA-first
plus RouterOS API fallback, and only then moves the binding and provisions the
new MAC. The voucher's original expiry and consumed session allowance are
preserved.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Protocol

from app.shared.clock import utcnow
from app.vouchers.domain.entities.voucher import Voucher
from app.vouchers.domain.exceptions import (
    ProvisioningFailed,
    VoucherDeviceNotVerified,
    VoucherExpired,
    VoucherNotFound,
    VoucherRouterUnavailable,
    VoucherSwitchConflict,
    VoucherSwitchCooldown,
    VoucherSwitchSecretInvalid,
    VoucherSwitchSecretLocked,
    VoucherSwitchSecretRequired,
    VoucherTrialNotSwitchable,
    VoucherVoided,
)
from app.vouchers.domain.services.provisioning_call import call_provision
from app.vouchers.domain.value_objects.mac_address import MacAddress
from app.vouchers.domain.value_objects.switch_secret import (
    normalise_switch_secret,
    verify_switch_secret,
)
from app.vouchers.domain.value_objects.voucher_code import VoucherCode

logger = logging.getLogger(__name__)


class SwitchProvisioner(Protocol):
    def provision(
        self,
        *,
        voucher: Voucher,
        mac: MacAddress,
        expires_at: datetime,
        session_timeout_seconds: int | None = None,
        remaining_bytes: int | None = None,
    ) -> None: ...


class SwitchRouterBinding(Protocol):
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


class SwitchMacVerifier(Protocol):
    def verify(self, *, branch_id: int, mac: MacAddress) -> bool: ...


class SwitchCoaSender(Protocol):
    def disconnect(
        self, *, username: str, device_ip: str, mac_address: str | None = None
    ) -> bool: ...


class SwitchCoaVerifier(Protocol):
    def verify_disconnect(
        self,
        *,
        branch_id: int,
        username: str,
        device_ip: str | None = None,
        mac_address: str | None = None,
    ) -> bool: ...


@dataclass(frozen=True, slots=True)
class SwitchVoucherSessionCommand:
    voucher_code: str
    branch_id: int
    mac_address: str
    switch_secret: str = ""


@dataclass(slots=True)
class SwitchVoucherSessionResult:
    voucher: Voucher
    switched_devices: list[str]
    cooldown_seconds: int


class SwitchVoucherSessionHandler:
    def __init__(
        self,
        *,
        vouchers: Any,
        provisioner: SwitchProvisioner,
        router_binding: SwitchRouterBinding | None = None,
        mac_verifier: SwitchMacVerifier | None = None,
        live_sessions: Any | None = None,
        live_reader: Any | None = None,
        coa_sender: SwitchCoaSender | None = None,
        coa_verifier: SwitchCoaVerifier | None = None,
        devices: Any | None = None,
        adapter_factory: Any | None = None,
        branches: Any | None = None,
        cooldown_seconds: int = 300,
        clock: Callable[[], datetime] = utcnow,
        lock_timeout_seconds: int = 5,
        verification_attempts: int = 1,
        verification_delay_seconds: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
        max_secret_attempts: int = 5,
        secret_lock_seconds: int = 900,
    ) -> None:
        self._vouchers = vouchers
        self._provisioner = provisioner
        self._router_binding = router_binding
        self._mac_verifier = mac_verifier
        self._live_sessions = live_sessions or live_reader
        self._coa_sender = coa_sender
        self._coa_verifier = coa_verifier
        self._devices = devices
        self._adapters = adapter_factory
        self._branches = branches
        self._cooldown_seconds = max(0, int(cooldown_seconds))
        self._clock = clock
        self._lock_timeout_seconds = max(0, int(lock_timeout_seconds))
        self._max_secret_attempts = max(1, int(max_secret_attempts))
        self._secret_lock_seconds = max(1, int(secret_lock_seconds))
        self._verification_attempts = max(1, int(verification_attempts))
        self._verification_delay_seconds = max(
            0.0, float(verification_delay_seconds)
        )
        self._sleep = sleep

    def handle(
        self, command: SwitchVoucherSessionCommand
    ) -> SwitchVoucherSessionResult:
        code = VoucherCode(command.voucher_code)
        mac = MacAddress(command.mac_address)
        now = self._clock()
        voucher = self._vouchers.get_by_code(code.value)
        if voucher is None or int(voucher.branch_id) != int(command.branch_id):
            raise VoucherNotFound()
        if voucher.id is None:
            raise VoucherNotFound()
        voucher_id = int(voucher.id)

        lock_taken = False
        # Persist any lazy secret backfill before taking the switch lock: the
        # handler takes a fresh snapshot after acquiring the lock (rollback),
        # which would otherwise discard a newly generated legacy secret and
        # make it differ from the one the caller was shown.
        committer = getattr(self._vouchers, "commit", None)
        if callable(committer):
            try:
                committer()
            except Exception:  # noqa: BLE001 - best effort before lock
                logger.warning(
                    "Could not persist pre-switch state for voucher %s",
                    voucher_id,
                    exc_info=True,
                )
        acquirer = getattr(self._vouchers, "acquire_switch_lock", None)
        if callable(acquirer):
            try:
                lock_taken = bool(
                    acquirer(
                        voucher_id,
                        timeout_seconds=self._lock_timeout_seconds,
                    )
                )
            except TypeError:
                lock_taken = bool(acquirer(voucher_id))
            if not lock_taken:
                raise VoucherSwitchConflict()
        try:
            if lock_taken:
                # Start a fresh snapshot after acquiring the lock so a second
                # concurrent switch sees the winner's committed last_switched_at
                # and bindings instead of its pre-lock REPEATABLE READ view.
                rollback = getattr(self._vouchers, "rollback", None)
                if callable(rollback):
                    rollback()
                refreshed = self._vouchers.get_by_code(code.value)
                if refreshed is None or int(refreshed.branch_id) != int(
                    command.branch_id
                ):
                    raise VoucherNotFound()
                voucher = refreshed

            expires_at, remaining = self._validate_active(
                voucher, branch_id=command.branch_id, now=now
            )
            self._verify_switch_secret(
                voucher, command.switch_secret, now=now
            )
            self._check_cooldown(voucher, now)
            result = self._switch(
                voucher=voucher,
                mac=mac,
                expires_at=expires_at,
                remaining=remaining,
                now=now,
            )
            if lock_taken:
                committer = getattr(self._vouchers, "commit", None)
                if callable(committer):
                    committer()
            return result
        except Exception:
            if lock_taken:
                rollback = getattr(self._vouchers, "rollback", None)
                if callable(rollback):
                    try:
                        rollback()
                    except Exception:  # noqa: BLE001
                        logger.warning(
                            "Could not roll back failed switch for voucher %s",
                            voucher_id,
                            exc_info=True,
                        )
            raise
        finally:
            if lock_taken:
                releaser = getattr(self._vouchers, "release_switch_lock", None)
                if callable(releaser):
                    try:
                        releaser(voucher_id)
                    except Exception:  # noqa: BLE001 - connection close frees it
                        logger.warning(
                            "Could not release switch lock for voucher %s",
                            voucher_id,
                            exc_info=True,
                        )

    def _validate_active(
        self, voucher: Voucher, *, branch_id: int, now: datetime
    ) -> tuple[datetime, int]:
        if int(voucher.branch_id) != int(branch_id) or voucher.id is None:
            raise VoucherNotFound()
        if voucher.status.value == "VOID":
            raise VoucherVoided()
        if voucher.status.value == "EXPIRED":
            raise VoucherExpired(voucher.expires_at)
        if str(voucher.plan_type).upper().endswith("FREE_TRIAL"):
            raise VoucherTrialNotSwitchable()
        if voucher.status.value not in ("USED", "IN_USE"):
            raise VoucherSwitchConflict(
                "This voucher is not active and cannot be switched."
            )
        expires_at = voucher.expires_at
        if expires_at is None:
            start = voucher.used_at or now
            expires_at = voucher.expiry_from(start)
        if expires_at <= now:
            raise VoucherExpired(voucher.expires_at)
        remaining = self._remaining_seconds(voucher)
        if remaining <= 0:
            raise VoucherExpired(voucher.expires_at)
        remaining_bytes = self._remaining_bytes(voucher)
        if remaining_bytes is not None and remaining_bytes <= 0:
            raise VoucherExpired(voucher.expires_at)
        return expires_at, remaining

    # ------------------------------------------------------------- internals
    def _switch(
        self,
        *,
        voucher: Voucher,
        mac: MacAddress,
        expires_at: datetime,
        remaining: int,
        now: datetime,
    ) -> SwitchVoucherSessionResult:
        assert voucher.id is not None
        voucher_id = voucher.id
        branch_id = int(voucher.branch_id)
        username = voucher.hidden_username

        if self._mac_verifier is not None:
            try:
                verified = bool(
                    self._mac_verifier.verify(branch_id=branch_id, mac=mac)
                )
            except Exception:  # noqa: BLE001 - absence/unreachable both fail closed
                verified = False
            if not verified:
                raise VoucherDeviceNotVerified()

        snapshot = self._read_live(branch_id, username, mac.value)
        if snapshot is None or not snapshot["reachable"]:
            raise VoucherRouterUnavailable()
        raw_sessions = snapshot["sessions"]
        live_sessions = [
            item for item in raw_sessions if _session_mac(item) is not None
        ]
        live_macs = _unique_macs(_session_mac(item) for item in live_sessions)

        initial_bindings = self._list_bindings(voucher_id)
        initial_bindings_by_mac = {
            str(_binding_mac(binding) or "").upper(): binding
            for binding in initial_bindings
            if _binding_mac(binding)
        }
        reconcile = getattr(self._vouchers, "reconcile_bindings", None)
        if callable(reconcile):
            active_bindings = list(
                reconcile(
                    voucher_id,
                    live_sessions=live_sessions,
                    branch_id=branch_id,
                    at=now,
                )
                or []
            )
        else:
            active_bindings = list(initial_bindings)
        bindings_by_mac = {
            str(_binding_mac(binding) or "").upper(): binding
            for binding in active_bindings
            if _binding_mac(binding)
        }

        switched_devices: list[str] = []
        stale_macs = [
            mac_value
            for mac_value in (
                str(_binding_mac(binding) or "").upper()
                for binding in initial_bindings
            )
            if mac_value
            and mac_value not in live_macs
            and mac_value != mac.value
        ]
        for stale_mac in stale_macs:
            stale_binding = next(
                (
                    binding
                    for binding in initial_bindings
                    if str(_binding_mac(binding) or "").upper() == stale_mac
                ),
                None,
            )
            # Reconcile normally released it already; keep this idempotent.
            if stale_mac not in bindings_by_mac:
                self._release_binding(
                    voucher_id, stale_mac, stale_binding, "STALE", now
                )

        if mac.value in live_macs:
            # This device is already live; reconcile and return idempotently.
            self._upsert_binding(voucher_id, branch_id, mac.value, now)
            updated = self._finish_voucher(voucher_id, mac.value, now)
            self._sync_radius(updated, self._active_binding_macs(voucher_id, mac.value))
            return SwitchVoucherSessionResult(
                voucher=updated,
                switched_devices=[],
                cooldown_seconds=self._cooldown_seconds,
            )

        max_devices = max(1, int(voucher.max_devices or 1))
        excess_count = max(0, len(live_macs) - max_devices + 1)
        candidates: list[tuple[datetime, int, str, Any]] = []
        seen: set[str] = set()
        for session in live_sessions:
            smac = _session_mac(session)
            if not smac or smac == mac.value or smac in seen:
                continue
            seen.add(smac)
            binding = initial_bindings_by_mac.get(smac) or bindings_by_mac.get(smac)
            order_time = None
            if binding is not None:
                order_time = getattr(binding, "last_seen_at", None) or getattr(
                    binding, "bound_at", None
                )
            if order_time is None:
                uptime = int(getattr(session, "uptime_seconds", 0) or 0)
                order_time = now - timedelta(seconds=uptime) if uptime else now
            binding_id = int(getattr(binding, "id", 0) or 0) if binding else 0
            candidates.append((order_time, binding_id, smac, session))
        candidates.sort(key=lambda item: (item[0], item[1], item[2]))
        targets = candidates[:excess_count]

        for _order, _bid, target_mac, target_session in targets:
            self._kick_target(
                voucher=voucher,
                branch_id=branch_id,
                username=username,
                target_mac=target_mac,
                target_session=target_session,
                all_sessions=live_sessions,
                now=now,
            )
            switched_devices.append(target_mac)

        # Confirmed removal: now release/cleanup old bindings and router rules.
        for old_mac in [*stale_macs, *switched_devices]:
            binding = bindings_by_mac.get(old_mac)
            reason = "SWITCH" if old_mac in switched_devices else "STALE"
            self._release_binding(voucher_id, old_mac, binding, reason, now)
            self._unbind_router(
                branch_id=branch_id,
                mac_address=old_mac,
                voucher_code=voucher.code.value,
                remove_data_cap=voucher.data_limit_gb is not None,
            )

        # Provision the new MAC while preserving the voucher's original window.
        try:
            call_provision(
                self._provisioner,
                voucher=voucher,
                mac=mac,
                expires_at=expires_at,
                session_timeout_seconds=remaining,
                remaining_bytes=self._remaining_bytes(voucher),
            )
        except Exception as exc:  # noqa: BLE001 - map to domain provisioning error
            logger.exception(
                "Switch provisioning failed for voucher %s",
                voucher.code.masked,
            )
            raise ProvisioningFailed() from exc

        self._upsert_binding(voucher_id, branch_id, mac.value, now)
        remaining_macs = self._active_binding_macs(voucher_id, mac.value)
        updated = self._finish_voucher(voucher_id, mac.value, now)
        self._sync_radius(updated, remaining_macs)
        self._bind_router(
            branch_id=branch_id,
            mac_address=mac.value,
            voucher_code=voucher.code.value,
            max_devices=voucher.max_devices,
            rate_limit=voucher.rate_limit,
            username=voucher.hidden_username,
        )
        return SwitchVoucherSessionResult(
            voucher=updated,
            switched_devices=switched_devices,
            cooldown_seconds=self._cooldown_seconds,
        )

    def _kick_target(
        self,
        *,
        voucher: Voucher,
        branch_id: int,
        username: str,
        target_mac: str,
        target_session: Any,
        all_sessions: list[Any],
        now: datetime,
    ) -> None:
        del all_sessions
        nas_ip = self._resolve_nas_ip(
            voucher=voucher,
            branch_id=branch_id,
            target_session=target_session,
        )
        coa_acknowledged = False
        if self._coa_sender is not None and nas_ip:
            try:
                coa_acknowledged = bool(
                    self._coa_sender.disconnect(
                        username=username,
                        device_ip=nas_ip,
                        mac_address=target_mac,
                    )
                )
            except TypeError:
                try:
                    coa_acknowledged = bool(
                        self._coa_sender.disconnect(
                            username=username, device_ip=nas_ip
                        )
                    )
                except Exception:  # noqa: BLE001 - fall through to API kick
                    coa_acknowledged = False
            except Exception:  # noqa: BLE001 - fall through to API kick
                coa_acknowledged = False

        if coa_acknowledged:
            if self._coa_verifier is not None:
                try:
                    verified = bool(
                        self._coa_verifier.verify_disconnect(
                            branch_id=branch_id,
                            username=username,
                            device_ip=nas_ip,
                            mac_address=target_mac,
                        )
                    )
                except Exception:  # noqa: BLE001
                    verified = False
                if verified:
                    return
            elif self._verify_absent(branch_id, username, target_mac, nas_ip):
                return

        # RouterOS API fallback: remove the specific active session(s).
        router = self._resolve_router(branch_id, target_session, nas_ip)
        api_unreachable = False
        if router is not None and self._adapters is not None:
            adapter = self._adapters(router)
            try:
                adapter.open()
                rows = adapter.list_active_sessions() or []
                matched = [
                    row
                    for row in rows
                    if isinstance(row, dict) and _row_matches(row, target_mac, target_session)
                ]
                for row in matched:
                    active_id = row.get(".id") or row.get("id")
                    if active_id:
                        adapter.remove_active_session(str(active_id))
            except Exception:  # noqa: BLE001 - API unavailable/unreachable
                api_unreachable = True
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
        elif router is None:
            api_unreachable = True

        if self._verify_absent(branch_id, username, target_mac, nas_ip):
            return
        if api_unreachable:
            raise VoucherRouterUnavailable()
        raise VoucherSwitchConflict(
            "The previous session could not be disconnected. Please try again."
        )

    def _verify_absent(
        self,
        branch_id: int,
        username: str,
        target_mac: str,
        nas_ip: str | None,
    ) -> bool:
        for attempt in range(self._verification_attempts):
            snapshot = self._read_live(branch_id, username, target_mac)
            if snapshot is not None and snapshot["reachable"]:
                if target_mac not in _unique_macs(
                    _session_mac(item) for item in snapshot["sessions"]
                ):
                    return True
                return False
            if attempt + 1 < self._verification_attempts:
                self._sleep(self._verification_delay_seconds)
        del nas_ip
        return False

    def _remaining_bytes(self, voucher: Voucher) -> int | None:
        """Remaining byte allowance (None for unlimited plans)."""
        cap = voucher.data_limit_bytes
        if cap is None:
            return None
        reader = getattr(self._vouchers, "used_data_bytes", None)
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

    def _resolve_nas_ip(
        self,
        *,
        voucher: Voucher,
        branch_id: int,
        target_session: Any,
    ) -> str | None:
        candidates: list[str] = []
        router_ip = _session_value(target_session, "router_ip", "nas_ip")
        if router_ip:
            candidates.append(str(router_ip))
        router_id = _session_value(target_session, "router_id")
        if router_id is not None and self._devices is not None:
            getter = getattr(self._devices, "get", None)
            try:
                device = getter(router_id) if callable(getter) else None
            except Exception:  # noqa: BLE001
                device = None
            host_ip = getattr(device, "host_ip", None) if device is not None else None
            if host_ip:
                candidates.append(str(host_ip))
        nas_reader = getattr(self._vouchers, "active_session_nas_ips", None)
        if callable(nas_reader):
            try:
                candidates.extend(str(value) for value in (nas_reader(voucher.hidden_username) or []))
            except Exception:  # noqa: BLE001
                logger.debug("Could not read active NAS IPs", exc_info=True)
        if self._branches is not None:
            getter = getattr(self._branches, "get", None)
            try:
                branch = getter(branch_id) if callable(getter) else None
            except Exception:  # noqa: BLE001
                branch = None
            device_ip = getattr(branch, "device_ip", None) if branch is not None else None
            if device_ip:
                candidates.append(str(device_ip))
        for candidate in candidates:
            value = str(candidate or "").strip()
            if value:
                return value
        return None

    def _resolve_router(
        self, branch_id: int, target_session: Any, nas_ip: str | None
    ) -> Any | None:
        if self._devices is None:
            return None
        routers: list[Any] | None = None
        router_id = _session_value(target_session, "router_id")
        if router_id is not None and self._adapters is not None:
            getter = getattr(self._devices, "get", None)
            try:
                device = getter(router_id) if callable(getter) else None
            except Exception:  # noqa: BLE001
                device = None
            if device is not None:
                return device
        try:
            routers, _ = self._devices.list(
                branch_id=branch_id,
                status=None,
                search=None,
                offset=0,
                limit=50,
            )
        except Exception:  # noqa: BLE001
            routers = []
        routers = list(routers or [])
        if nas_ip:
            for router in routers:
                if str(getattr(router, "host_ip", "")) == str(nas_ip):
                    return router
        if not routers:
            return None
        if router_id is not None:
            for router in routers:
                if str(getattr(router, "id", "")) == str(router_id):
                    return router
        return routers[0]

    def _read_live(
        self, branch_id: int, username: str, mac_address: str
    ) -> dict[str, Any] | None:
        if self._live_sessions is None:
            return None
        try:
            snapshot = self._live_sessions.read(
                branch_id=branch_id,
                username=username,
                mac_address=mac_address,
            )
        except TypeError:
            try:
                snapshot = self._live_sessions.read(branch_id, mac_address)
            except Exception:  # noqa: BLE001
                return None
        except Exception:  # noqa: BLE001
            return None
        if isinstance(snapshot, dict):
            reachable = bool(snapshot.get("reachable"))
            sessions = snapshot.get("sessions")
            if sessions is None:
                sessions = snapshot.get("active_sessions")
            if sessions is None and snapshot.get("active"):
                sessions = [{"mac_address": mac_address}]
            return {"reachable": reachable, "sessions": list(sessions or [])}
        reachable = bool(getattr(snapshot, "reachable", False))
        sessions = getattr(snapshot, "sessions", None)
        if sessions is None:
            sessions = getattr(snapshot, "active_sessions", None)
        if sessions is None and getattr(snapshot, "active", False):
            sessions = [{"mac_address": mac_address}]
        return {"reachable": reachable, "sessions": list(sessions or [])}

    def _remaining_seconds(self, voucher: Voucher) -> int:
        reader = getattr(self._vouchers, "used_session_seconds", None)
        used = 0
        if callable(reader):
            try:
                used = max(0, int(reader(voucher.hidden_username) or 0))
            except Exception:  # noqa: BLE001
                used = 0
        return max(0, voucher.duration_seconds - used)

    def _verify_switch_secret(
        self, voucher: Voucher, provided: str | None, *, now: datetime
    ) -> None:
        """Require the per-voucher secret; track and lock failed attempts."""
        locked_until = getattr(voucher, "switch_locked_until", None)
        if locked_until is not None and locked_until > now:
            raise VoucherSwitchSecretLocked(
                self._seconds_until(locked_until, now)
            )
        candidate = normalise_switch_secret(provided)
        if not candidate:
            raise VoucherSwitchSecretRequired()
        expected = str(getattr(voucher, "switch_secret", "") or "")
        if not expected or not verify_switch_secret(expected, candidate):
            state = self._record_switch_secret_failure(voucher, now)
            locked_until = (
                state.get("locked_until")
                if isinstance(state, dict)
                else None
            )
            if (isinstance(state, dict) and state.get("locked")) or (
                locked_until is not None and locked_until > now
            ):
                raise VoucherSwitchSecretLocked(
                    self._seconds_until(locked_until, now)
                    if locked_until is not None
                    else self._secret_lock_seconds
                )
            raise VoucherSwitchSecretInvalid()
        self._clear_switch_secret_failures(voucher, now)

    @staticmethod
    def _seconds_until(target: datetime, now: datetime) -> int:
        return max(1, int((target - now).total_seconds() + 0.999))

    def _record_switch_secret_failure(
        self, voucher: Voucher, now: datetime
    ) -> dict[str, Any]:
        recorder = getattr(self._vouchers, "record_switch_failure", None)
        if not callable(recorder):
            return {}
        try:
            state = recorder(
                voucher.id,
                now=now,
                max_attempts=self._max_secret_attempts,
                lock_seconds=self._secret_lock_seconds,
            )
        except TypeError:
            state = recorder(voucher.id, now)
        except Exception:  # noqa: BLE001 - lockout bookkeeping is best effort
            logger.warning(
                "Could not record switch-secret failure for voucher %s",
                voucher.id,
                exc_info=True,
            )
            return {}
        # The request transaction is rolled back when we raise; persist the
        # failed-attempt counter/lock so brute-force protection survives.
        committer = getattr(self._vouchers, "commit", None)
        if callable(committer):
            try:
                committer()
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Could not persist switch-secret failure for voucher %s",
                    voucher.id,
                    exc_info=True,
                )
        return state if isinstance(state, dict) else {}

    def _clear_switch_secret_failures(
        self, voucher: Voucher, now: datetime
    ) -> None:
        clearer = getattr(self._vouchers, "clear_switch_failures", None)
        if not callable(clearer):
            return
        try:
            clearer(voucher.id, now=now)
        except TypeError:
            clearer(voucher.id, now)
        except Exception:  # noqa: BLE001 - best effort
            logger.warning(
                "Could not clear switch-secret attempts for voucher %s",
                voucher.id,
                exc_info=True,
            )

    def _check_cooldown(self, voucher: Voucher, now: datetime) -> None:
        last = getattr(voucher, "last_switched_at", None)
        if last is None or self._cooldown_seconds <= 0:
            return
        elapsed = (now - last).total_seconds()
        if elapsed < self._cooldown_seconds:
            remaining = int(self._cooldown_seconds - elapsed + 0.999)
            raise VoucherSwitchCooldown(
                max(1, min(self._cooldown_seconds, remaining))
            )

    def _list_bindings(self, voucher_id: int) -> list[Any]:
        lister = getattr(self._vouchers, "list_active_bindings", None)
        if not callable(lister):
            return []
        try:
            return list(lister(voucher_id) or [])
        except Exception:  # noqa: BLE001
            return []

    def _upsert_binding(
        self, voucher_id: int, branch_id: int, mac_address: str, now: datetime
    ) -> None:
        upsert = getattr(self._vouchers, "upsert_active_binding", None)
        if not callable(upsert):
            return
        try:
            upsert(
                voucher_id=voucher_id,
                branch_id=branch_id,
                mac_address=mac_address,
                at=now,
                bound_at=now,
                seen_at=now,
            )
        except TypeError:
            upsert(voucher_id, branch_id, mac_address, at=now)

    def _release_binding(
        self,
        voucher_id: int,
        mac_address: str,
        binding: Any | None,
        reason: str,
        now: datetime,
    ) -> None:
        by_mac = getattr(self._vouchers, "release_binding_by_mac", None)
        if callable(by_mac):
            by_mac(
                voucher_id,
                mac_address,
                released_at=now,
                reason=reason,
            )
            return
        releaser = getattr(self._vouchers, "release_binding", None)
        if not callable(releaser):
            return
        binding_id = getattr(binding, "id", None) if binding is not None else None
        if binding_id is not None:
            try:
                releaser(binding_id, reason=reason, now=now)
                return
            except TypeError:
                pass
        try:
            releaser(voucher_id, mac_address, released_at=now, reason=reason)
        except TypeError:
            releaser(voucher_id, mac_address, reason, now)

    def _active_binding_macs(self, voucher_id: int, new_mac: str) -> list[str]:
        bindings = self._list_bindings(voucher_id)
        macs = _unique_macs(_binding_mac(binding) for binding in bindings)
        if new_mac not in macs:
            macs.insert(0, new_mac)
        return macs

    def _finish_voucher(self, voucher_id: int, mac_address: str, now: datetime) -> Voucher:
        updated: Voucher | None = None
        rebind = getattr(self._vouchers, "rebind_active_mac", None)
        if callable(rebind):
            updated = rebind(voucher_id, active_mac=mac_address, at=now)
        setter = getattr(self._vouchers, "set_last_switched_at", None)
        if callable(setter):
            fresh = setter(voucher_id, at=now)
            if fresh is not None:
                updated = fresh
        if updated is None:
            getter = getattr(self._vouchers, "get", None)
            if callable(getter):
                updated = getter(voucher_id)
        if updated is None:
            raise VoucherNotFound()
        return updated

    def _sync_radius(self, voucher: Voucher, macs: list[str]) -> None:
        sync = getattr(self._provisioner, "sync_binding_macs", None)
        if not callable(sync):
            return
        unique = _unique_macs(macs)
        if not unique:
            return
        try:
            sync(username=voucher.hidden_username, mac_addresses=unique)
        except Exception:  # noqa: BLE001 - best effort after provision
            logger.warning(
                "Could not sync Calling-Station-Id rows for %s",
                voucher.code.masked,
                exc_info=True,
            )

    def _bind_router(
        self,
        *,
        branch_id: int,
        mac_address: str,
        voucher_code: str,
        max_devices: int | None = None,
        rate_limit: str | None = None,
        username: str | None = None,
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
            )
        except Exception:  # noqa: BLE001
            logger.warning(
                "RouterOS binding failed during switch for %s",
                voucher_code,
                exc_info=True,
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
                "RouterOS unbind failed during switch for %s",
                voucher_code,
                exc_info=True,
            )


def _session_value(item: Any, *keys: str) -> Any:
    if isinstance(item, dict):
        for key in keys:
            value = item.get(key)
            if value is not None:
                return value
        return None
    for key in keys:
        value = getattr(item, key, None)
        if value is not None:
            return value
    return None


def _session_mac(item: Any) -> str | None:
    if isinstance(item, dict):
        raw = item.get("mac_address") or item.get("mac-address") or item.get("mac")
    else:
        raw = (
            getattr(item, "mac_address", None)
            or getattr(item, "mac", None)
        )
    return _normalise_mac(raw)


def _normalise_mac(value: Any) -> str | None:
    if not value:
        return None
    try:
        return MacAddress.coerce(str(value)).value
    except Exception:  # noqa: BLE001
        return str(value).strip().replace("-", ":").upper() or None


def _binding_mac(binding: Any) -> str | None:
    if isinstance(binding, dict):
        raw = binding.get("mac_address") or binding.get("mac")
    else:
        raw = getattr(binding, "mac_address", None)
    return _normalise_mac(raw)


def _unique_macs(values: Any) -> list[str]:
    ordered: list[str] = []
    for value in values:
        if not value:
            continue
        mac = str(value).upper()
        if mac not in ordered:
            ordered.append(mac)
    return ordered


def _row_matches(row: dict[str, Any], mac_address: str, target_session: Any) -> bool:
    wanted = str(mac_address).upper()
    row_mac = _normalise_mac(
        row.get("mac-address")
        or row.get("mac_address")
        or row.get("caller-id")
        or row.get("calling-station-id")
    )
    if row_mac:
        return row_mac == wanted
    target_id = getattr(target_session, "session_id", None) if target_session is not None else None
    row_id = row.get(".id") or row.get("id")
    if target_id and row_id and str(target_id) == str(row_id):
        return True
    return False
