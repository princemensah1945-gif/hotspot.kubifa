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
from app.shared.units import GIGABYTE_BYTES

ACTIVE = "ACTIVE"
DISCONNECTED = "DISCONNECTED"
EXPIRED = "EXPIRED"
HIDDEN = "HIDDEN"
NOT_FOUND = "NOT_FOUND"
#: Router API unreachable and no fresh interim accounting confirms a session.
UNKNOWN = "UNKNOWN"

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
    branch_name: str | None
    branch_location: str | None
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
    router_reachable: bool = False
    last_updated: datetime | None = None
    data_limit_gb: int | None = None
    remaining_bytes: int | None = None
    plan_name: str | None = None


class GetCustomerSessionHandler:
    def __init__(
        self,
        *,
        reader: CustomerSessionReader,
        live_reader: LiveSessionReader | None = None,
        clock: Callable[[], datetime] = utcnow,
        accounting_fresh_seconds: int = 600,
    ) -> None:
        self._reader = reader
        self._live_reader = live_reader
        self._clock = clock
        self._accounting_fresh_seconds = max(1, int(accounting_fresh_seconds))

    def handle(
        self, voucher_id: int, mac_address: str | None = None
    ) -> CustomerSessionDTO:
        now = self._clock()
        row = self._reader.read(voucher_id)
        if row is None:
            return _not_found(now)

        voucher_mac = row.get("mac_address")
        bound_macs = [
            _normalise_mac(value)
            for value in (row.get("active_bindings") or [])
            if _normalise_mac(value)
        ]
        allowed_macs = set(bound_macs)
        if not allowed_macs and voucher_mac:
            allowed_macs.add(_normalise_mac(voucher_mac))
        requested_mac = _normalise_mac(mac_address) if mac_address else ""
        if requested_mac and allowed_macs and requested_mac not in allowed_macs:
            return _not_found(now)
        live_mac = requested_mac or (
            bound_macs[0] if bound_macs else (str(voucher_mac) if voucher_mac else "")
        )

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
        if self._live_reader is not None and row.get("branch_id") and live_mac:
            live_state = self._live_reader.read(int(row["branch_id"]), live_mac)

        live_active = bool(live_state.get("active"))
        live_reachable = bool(live_state.get("reachable"))

        acct = row.get("acct") or {}
        open_rows = row.get("open_acct") or []
        allowance = _allowance_seconds(row["billing_cycle"], row["duration"])
        live_uptime = int(live_state.get("uptime_seconds") or 0)
        acct_used = int(acct.get("acctsessiontime") or 0)
        # Completed sessions + the current live session. Open radacct rows are
        # the same session the router reports (interim updates every 5 minutes);
        # exclude the live MAC so its counters are never added twice.
        open_totals = _open_accounting_totals(
            open_rows,
            exclude_mac=live_mac if live_active and live_mac else None,
        )
        if live_active:
            used = acct_used + live_uptime + open_totals.used_seconds
        else:
            used = acct_used + open_totals.used_seconds
        if used <= 0:
            used = _fallback_used_seconds(row, acct, open_totals, now)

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

        live_bytes_in = int(live_state.get("bytes_in") or 0) if live_active else 0
        live_bytes_out = int(live_state.get("bytes_out") or 0) if live_active else 0
        bytes_in = (
            int(acct.get("acctinputoctets") or 0)
            + live_bytes_in
            + open_totals.bytes_in
        )
        bytes_out = (
            int(acct.get("acctoutputoctets") or 0)
            + live_bytes_out
            + open_totals.bytes_out
        )
        data_limit_gb = row.get("data_limit_gb")
        cap_bytes = (
            int(data_limit_gb) * GIGABYTE_BYTES
            if data_limit_gb not in (None, 0)
            else None
        )
        used_bytes = max(0, bytes_in) + max(0, bytes_out)
        remaining_bytes = (
            max(0, cap_bytes - used_bytes) if cap_bytes is not None else None
        )
        if cap_bytes is not None and used_bytes >= cap_bytes:
            # A data cap is terminal: reflect expired + zero remaining bytes
            # even before the enforcement worker's DB commit is visible.
            expired = True
            remaining_bytes = 0
            hidden = False

        accounting_fresh = False
        if not live_active and open_totals.latest_at is not None:
            age = (now - _naive_utc(open_totals.latest_at)).total_seconds()
            accounting_fresh = age <= self._accounting_fresh_seconds

        if hidden:
            status = HIDDEN
        elif expired:
            status = EXPIRED
        elif live_active:
            status = ACTIVE
        elif live_reachable:
            status = DISCONNECTED
        elif accounting_fresh:
            # The router API is down, but the router is still sending interim
            # accounting: this is fresh evidence of an active session.
            status = ACTIVE
        else:
            # Do not claim ACTIVE when neither the router API nor fresh
            # accounting confirms it.
            status = UNKNOWN

        client_ip = (
            live_state.get("address")
            if live_active
            else open_totals.client_ip or acct.get("framedipaddress")
        )
        return CustomerSessionDTO(
            status=status,
            branch_id=row.get("branch_id"),
            branch_name=row.get("branch_name"),
            branch_location=row.get("branch_location"),
            voucher_code=None if hidden else _mask_code(row.get("code")),
            billing=_billing_label(row["billing_cycle"], row["duration"]),
            max_devices=row.get("max_devices"),
            started_at=row.get("used_at")
            or acct.get("acctstarttime")
            or open_totals.started_at,
            expires_at=expires_at,
            used_seconds=max(0, used),
            remaining_seconds=remaining,
            allowance_seconds=allowance,
            bytes_in=bytes_in,
            bytes_out=bytes_out,
            client_ip=client_ip,
            live=live_active,
            router_reachable=live_reachable,
            last_updated=now,
            data_limit_gb=(
                int(data_limit_gb)
                if data_limit_gb not in (None, 0)
                else None
            ),
            remaining_bytes=remaining_bytes,
            plan_name=row.get("plan_name"),
        )


def _not_found(now: datetime | None = None) -> CustomerSessionDTO:
    return CustomerSessionDTO(
        status=NOT_FOUND,
        branch_id=None,
        branch_name=None,
        branch_location=None,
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
        router_reachable=False,
        last_updated=now,
    )


def _allowance_seconds(billing_cycle: str, duration: int) -> int:
    unit = _SECONDS_PER_HOUR if str(billing_cycle).upper() == "HOURS" else _SECONDS_PER_DAY
    return int(duration) * unit


@dataclass(frozen=True, slots=True)
class _OpenAccountingTotals:
    used_seconds: int = 0
    bytes_in: int = 0
    bytes_out: int = 0
    started_at: datetime | None = None
    latest_at: datetime | None = None
    client_ip: str | None = None


def _fallback_used_seconds(
    row: dict[str, Any],
    acct: dict[str, Any],
    open_totals: _OpenAccountingTotals,
    now: datetime,
) -> int:
    start = (
        acct.get("acctstarttime")
        or open_totals.started_at
        or row.get("used_at")
    )
    start = _as_datetime(start)
    if start is None:
        return 0
    return max(0, int((now - _naive_utc(start)).total_seconds()))


def _open_accounting_totals(
    rows: list[dict[str, Any]], *, exclude_mac: str | None = None
) -> _OpenAccountingTotals:
    """Sum open radacct rows, optionally excluding the live session's MAC."""
    wanted_exclude = _normalise_mac(exclude_mac) if exclude_mac else None
    used = 0
    bytes_in = 0
    bytes_out = 0
    started_at: datetime | None = None
    latest_at: datetime | None = None
    client_ip: str | None = None
    for row in rows:
        row_mac = _normalise_mac(row.get("callingstationid"))
        if wanted_exclude and (not row_mac or row_mac == wanted_exclude):
            # Empty callingstationid cannot be proven to be a *different*
            # device, so exclude it with the live MAC rather than double count.
            continue
        used += int(row.get("acctsessiontime") or 0)
        bytes_in += int(row.get("acctinputoctets") or 0)
        bytes_out += int(row.get("acctoutputoctets") or 0)
        row_started = _as_datetime(row.get("acctstarttime"))
        if row_started is not None and (
            started_at is None or _naive_utc(row_started) < _naive_utc(started_at)
        ):
            started_at = row_started
        row_latest = _as_datetime(row.get("acctupdatetime")) or row_started
        if row_latest is not None and (
            latest_at is None or _naive_utc(row_latest) > _naive_utc(latest_at)
        ):
            latest_at = row_latest
        if client_ip is None:
            candidate = str(row.get("framedipaddress") or "").strip()
            if candidate:
                client_ip = candidate
    return _OpenAccountingTotals(
        used_seconds=used,
        bytes_in=bytes_in,
        bytes_out=bytes_out,
        started_at=started_at,
        latest_at=latest_at,
        client_ip=client_ip,
    )


def _as_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    from datetime import UTC

    return value.astimezone(UTC).replace(tzinfo=None)


def _normalise_mac(value: Any) -> str:
    raw = str(value or "").strip().replace("-", ":").replace(".", ":").upper()
    return raw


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
