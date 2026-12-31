"""CoA-first customer logout for the public status page.

The customer-session cookie already identifies the voucher, MAC, branch and
router. Logout tries an RFC 5176 Disconnect-Request to the router's RADIUS
endpoint (3799) first, verifies the live `/ip/hotspot/active` table through the
router API, and falls back to the existing API kick when CoA is unavailable or
did not clear the session.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from app.sessions.application.commands.kick_session import (
    KickSessionCommand,
    KickSessionHandler,
)
from app.shared.clock import utcnow

logger = logging.getLogger(__name__)


class VoucherReader(Protocol):
    def get(self, voucher_id: int) -> Any | None: ...


class CoaDisconnectSender(Protocol):
    def disconnect(self, *, username: str, device_ip: str) -> bool: ...


class LiveSessionStateReader(Protocol):
    def read(self, branch_id: int, mac_address: str) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class CustomerLogoutCommand:
    voucher_id: int
    mac: str
    branch_id: int
    router_id: int
    device_ip: str | None = None


@dataclass(frozen=True, slots=True)
class CustomerLogoutOutcome:
    kicked: bool
    method: str
    coa_attempted: bool = False
    coa_acknowledged: bool = False
    verified_offline: bool = False


class CustomerLogoutHandler:
    def __init__(
        self,
        *,
        vouchers: VoucherReader,
        coa_sender: CoaDisconnectSender | None,
        live_reader: LiveSessionStateReader | None,
        kick_handler: KickSessionHandler,
        radius_provisioner: Any | None = None,
        anti_tethering: Any | None = None,
        verification_attempts: int = 3,
        verification_delay_seconds: float = 0.2,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._vouchers = vouchers
        self._coa_sender = coa_sender
        self._live_reader = live_reader
        self._kick_handler = kick_handler
        self._radius_provisioner = radius_provisioner
        self._anti_tethering = anti_tethering
        self._verification_attempts = max(1, int(verification_attempts))
        self._verification_delay_seconds = max(
            0.0, float(verification_delay_seconds)
        )
        self._sleep = sleep

    def handle(self, command: CustomerLogoutCommand) -> CustomerLogoutOutcome:
        coa_attempted = False
        coa_acknowledged = False
        verified_offline = False

        username = self._username(command.voucher_id) if command.device_ip else None
        if (
            username
            and command.device_ip
            and self._coa_sender is not None
        ):
            coa_attempted = True
            try:
                coa_acknowledged = bool(
                    self._coa_sender.disconnect(
                        username=username, device_ip=command.device_ip
                    )
                )
            except Exception:  # noqa: BLE001 - fall back to the router API
                logger.warning(
                    "customer_logout coa_error voucher=%s mac=%s router=%s",
                    command.voucher_id,
                    command.mac,
                    command.router_id,
                    exc_info=True,
                )
                coa_acknowledged = False

            if coa_acknowledged:
                verified_offline, router_reachable = self._verify_offline(command)
                if verified_offline:
                    logger.info(
                        "customer_logout outcome=kicked method=coa "
                        "voucher=%s mac=%s router=%s",
                        command.voucher_id,
                        command.mac,
                        command.router_id,
                    )
                    self._release_binding(command)
                    self._cleanup_anti_tethering(command)
                    return CustomerLogoutOutcome(
                        kicked=True,
                        method="coa",
                        coa_attempted=True,
                        coa_acknowledged=True,
                        verified_offline=True,
                    )
                logger.warning(
                    "customer_logout coa_unverified "
                    "voucher=%s mac=%s router=%s reachable=%s",
                    command.voucher_id,
                    command.mac,
                    command.router_id,
                    router_reachable,
                )

        # Fallback (and the normal path when CoA is unavailable): router API
        # `/ip/hotspot/active/remove` via the existing KickSessionHandler.
        try:
            result = self._kick_handler.handle(
                KickSessionCommand(
                    mac=command.mac, device_id=command.router_id
                )
            )
        except Exception:
            if coa_acknowledged:
                # The NAS acknowledged Disconnect-Request; the router API is
                # unreachable for the post-CoA verification/fallback.
                logger.warning(
                    "customer_logout outcome=kicked method=coa_unverified "
                    "voucher=%s mac=%s router=%s api_verification=unavailable",
                    command.voucher_id,
                    command.mac,
                    command.router_id,
                    exc_info=True,
                )
                self._release_binding(command)
                self._cleanup_anti_tethering(command)
                return CustomerLogoutOutcome(
                    kicked=True,
                    method="coa_unverified",
                    coa_attempted=True,
                    coa_acknowledged=True,
                    verified_offline=False,
                )
            raise

        kicked = bool(getattr(result, "kicked", False))
        if kicked:
            self._release_binding(command)
            self._cleanup_anti_tethering(command)
        method = "api"
        if kicked and coa_attempted and not coa_acknowledged:
            method = "api_after_coa_failed"
        elif kicked and coa_acknowledged and not verified_offline:
            method = "api_after_coa_unverified"
        logger.info(
            "customer_logout outcome=%s method=%s coa_attempted=%s "
            "coa_ack=%s verified_offline=%s voucher=%s mac=%s router=%s",
            "kicked" if kicked else "not_kicked",
            method,
            coa_attempted,
            coa_acknowledged,
            verified_offline,
            command.voucher_id,
            command.mac,
            command.router_id,
        )
        return CustomerLogoutOutcome(
            kicked=kicked,
            method=method,
            coa_attempted=coa_attempted,
            coa_acknowledged=coa_acknowledged,
            verified_offline=verified_offline,
        )

    def _release_binding(self, command: CustomerLogoutCommand) -> None:
        now = utcnow()
        mac = str(command.mac or "").upper()
        released = False
        try:
            by_mac = getattr(self._vouchers, "release_binding_by_mac", None)
            if callable(by_mac):
                released = bool(
                    by_mac(
                        command.voucher_id,
                        mac,
                        released_at=now,
                        reason="LOGOUT",
                    )
                )
            else:
                releaser = getattr(self._vouchers, "release_binding", None)
                if callable(releaser):
                    released = bool(
                        releaser(
                            command.voucher_id,
                            mac,
                            released_at=now,
                            reason="LOGOUT",
                        )
                    )
        except Exception:  # noqa: BLE001 - logout should still succeed
            logger.warning(
                "customer_logout binding release failed voucher=%s mac=%s",
                command.voucher_id,
                mac,
                exc_info=True,
            )
        if not released or self._radius_provisioner is None:
            return
        try:
            voucher = self._vouchers.get(command.voucher_id)
            if voucher is None:
                return
            username = getattr(voucher, "hidden_username", None) or getattr(
                voucher, "radius_username", None
            )
            lister = getattr(self._vouchers, "list_active_bindings", None)
            remaining_macs: list[str] = []
            if callable(lister):
                for binding in lister(command.voucher_id) or []:
                    raw = (
                        binding.get("mac_address")
                        if isinstance(binding, dict)
                        else getattr(binding, "mac_address", None)
                    )
                    value = str(raw or "").strip().upper()
                    if value and value not in remaining_macs:
                        remaining_macs.append(value)
            sync = getattr(self._radius_provisioner, "sync_binding_macs", None)
            if username and callable(sync):
                sync(username=str(username), mac_addresses=remaining_macs)
        except Exception:  # noqa: BLE001 - best effort after disconnect
            logger.warning(
                "customer_logout radius binding sync failed voucher=%s",
                command.voucher_id,
                exc_info=True,
            )

    def _cleanup_anti_tethering(self, command: CustomerLogoutCommand) -> None:
        if self._anti_tethering is None:
            return
        try:
            voucher = self._vouchers.get(command.voucher_id)
            if voucher is None:
                return
            raw_code = getattr(voucher, "code", None)
            code = getattr(raw_code, "value", raw_code)
            if not code:
                return
            cleaner = getattr(self._anti_tethering, "remove_for_voucher", None)
            if callable(cleaner):
                cleaner(
                    branch_id=command.branch_id, voucher_code=str(code)
                )
                return
            remover = getattr(self._anti_tethering, "remove", None)
            if callable(remover):
                remover(
                    branch_id=command.branch_id,
                    voucher_code=str(code),
                    mac_address=command.mac,
                )
        except Exception:  # noqa: BLE001 - logout still succeeds
            logger.warning(
                "customer_logout anti-tethering cleanup failed voucher=%s",
                command.voucher_id,
                exc_info=True,
            )

    def _username(self, voucher_id: int) -> str | None:
        try:
            voucher = self._vouchers.get(voucher_id)
        except Exception:  # noqa: BLE001 - fall back to the router API
            logger.warning(
                "customer_logout voucher_lookup_failed voucher=%s",
                voucher_id,
                exc_info=True,
            )
            return None
        if voucher is None:
            return None
        username = getattr(voucher, "radius_username", None) or getattr(
            voucher, "hidden_username", None
        )
        return str(username) if username else None

    def _verify_offline(
        self, command: CustomerLogoutCommand
    ) -> tuple[bool, bool]:
        """Return (verified_offline, router_reachable) from the router API."""
        reachable = False
        for attempt in range(self._verification_attempts):
            try:
                state = (
                    self._live_reader.read(command.branch_id, command.mac)
                    if self._live_reader is not None
                    else {"reachable": False, "active": False}
                )
            except Exception:  # noqa: BLE001 - router API unavailable
                state = {"reachable": False, "active": False}
            reachable = bool(state.get("reachable"))
            active = bool(state.get("active"))
            if reachable and not active:
                return True, True
            if not reachable:
                return False, False
            if attempt + 1 < self._verification_attempts:
                self._sleep(self._verification_delay_seconds)
        return False, reachable
