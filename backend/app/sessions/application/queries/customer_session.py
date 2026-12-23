"""Customer-facing session summary for the public portal.

The customer's browser never talks to the router for this page: `/public/session`
requires the signed customer-session cookie, reads the voucher snapshot, sums all
`radacct` rows for the long RADIUS username and overlays live
`/ip/hotspot/active` state from the branch router.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from app.shared.clock import utcnow

ACTIVE = "ACTIVE"
DISCONNECTED = "DISCONNECTED"
EXPIRED = "EXPIRED"
HIDDEN = "HIDDEN"
NOT_FOUND = "NOT_FOUND"

_SECONDS_PER_HOUR = 3600
_SECONDS_PER_DAY = 86_400


class CustomerSessionReader(Protocol):
    """Return the voucher snapshot plus summed accounting for one voucher id."""

    def read(self, voucher_id: int) -> dict[str, Any] | None: ...


class LiveSessionReader(Protocol):
    """Return live router active-session state for a branch + MAC."""

    def read(self, branch_id: int, mac_address: str) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class CustomerSessionDTO:
    status: str
    branch_id: int | None
    voucher_code: str | None
    billing: str | None
    max_devices: int | None
    started_at: datetime | None
    expires_at: datetime | None
    used_seconds: int
    remaining_seconds: int | None
    allowance_seconds: int | None
    bytes_in: int
    bytes_out: int
    client_ip: str | None
    live: bool = False


class GetCustomerSessionHandler:
    def __init__(
        self,
        *,
        reader: CustomerSessionReader,
        live_reader: LiveSessionReader | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._reader = reader
        self._live_reader = live_reader
        self._clock = clock

    def handle(
        self, voucher_id: int, mac_address: str | None = None
    ) -> CustomerSessionDTO:
        row = self._reader.read(voucher_id)
        if row is None:
            return _not_found()

        now = self._clock()
        voucher_mac = row.get("mac_address")
        if mac_address and voucher_mac and str(mac_address).upper() != str(voucher_mac).upper():
            return _not_found()

        trial = str(row.get("plan_type") or "").upper() == "FREE_TRIAL"
        trial_expires = row.get("trial_expires_at")
        deactivated = row.get("deactivated_at") is not None
        expired = (
            row.get("status") == "EXPIRED"
            or (row.get("expires_at") is not None and now >= row["expires_at"])
            or (trial and trial_expires is not None and now >= trial_expires)
        )
        hidden = deactivated or (trial and row.get("status") == "EXPIRED")

        live_state: dict[str, Any] = {"reachable": False, "active": False}
        if self._live_reader is not None and row.get("branch_id") and voucher_mac:
            live_state = self._live_reader.read(int(row["branch_id"]), str(voucher_mac))

        live_active = bool(live_state.get("active"))
        live_reachable = bool(live_state.get("reachable"))

        acct = row.get("acct") or {}
        allowance = _allowance_seconds(row["billing_cycle"], row["duration"])
        live_uptime = int(live_state.get("uptime_seconds") or 0)
        acct_used = int(acct.get("acctsessiontime") or 0)
        # Completed sessions + the current live session: resuming after a pause
        # continues from where the customer stopped instead of starting at 0.
        used = acct_used + (live_uptime if live_active else 0)
        if used <= 0:
            used = _fallback_used_seconds(row, acct, now)

        expires_at = trial_expires if trial and trial_expires is not None else row.get("expires_at")
        # One remaining clock: whichever limit is reached first ends the session.
        limits: list[int] = []
        if allowance:
            limits.append(max(0, allowance - used))
        if expires_at is not None:
            limits.append(max(0, int((expires_at - now).total_seconds())))
        remaining = min(limits) if limits else None
        if remaining is not None and remaining <= 0:
            expired = True

        if hidden:
            status = HIDDEN
        elif expired:
            status = EXPIRED
        elif live_active:
            status = ACTIVE
        elif live_reachable:
            status = DISCONNECTED
        else:
            status = ACTIVE
        bytes_in = int(acct.get("acctinputoctets") or 0) + (
            int(live_state.get("bytes_in") or 0) if live_active else 0
        )
        bytes_out = int(acct.get("acctoutputoctets") or 0) + (
            int(live_state.get("bytes_out") or 0) if live_active else 0
        )
        client_ip = (
            live_state.get("address")
            if live_active
            else acct.get("framedipaddress")
        )
        return CustomerSessionDTO(
            status=status,
            branch_id=row.get("branch_id"),
            voucher_code=None if hidden else _mask_code(row.get("code")),
            billing=_billing_label(row["billing_cycle"], row["duration"]),
            max_devices=row.get("max_devices"),
            started_at=row.get("used_at") or acct.get("acctstarttime"),
            expires_at=expires_at,
            used_seconds=max(0, used),
            remaining_seconds=remaining,
            allowance_seconds=allowance,
            bytes_in=bytes_in,
            bytes_out=bytes_out,
            client_ip=client_ip,
            live=live_active,
        )


def _not_found() -> CustomerSessionDTO:
    return CustomerSessionDTO(
        status=NOT_FOUND,
        branch_id=None,
        voucher_code=None,
        billing=None,
        max_devices=None,
        started_at=None,
        expires_at=None,
        used_seconds=0,
        remaining_seconds=None,
        allowance_seconds=None,
        bytes_in=0,
        bytes_out=0,
        client_ip=None,
        live=False,
    )


def _allowance_seconds(billing_cycle: str, duration: int) -> int:
    unit = _SECONDS_PER_HOUR if str(billing_cycle).upper() == "HOURS" else _SECONDS_PER_DAY
    return int(duration) * unit


def _fallback_used_seconds(
    row: dict[str, Any], acct: dict[str, Any], now: datetime
) -> int:
    start = acct.get("acctstarttime") or row.get("used_at")
    if start is None:
        return 0
    return max(0, int((now - start).total_seconds()))


def _billing_label(billing_cycle: str, duration: int) -> str:
    unit = "hour" if str(billing_cycle).upper() == "HOURS" else "day"
    return f"{duration} {unit}" + ("" if duration == 1 else "s")


def _mask_code(code: str | None) -> str | None:
    """Return a display-safe masked code; never the full code."""
    if not code:
        return None
    clean = str(code).replace("-", "").strip().upper()
    if len(clean) >= 13:
        return f"{clean[:4]}-****-****-*****"
    if len(clean) >= 4:
        return f"{clean[:2]}******"
    return "****"
