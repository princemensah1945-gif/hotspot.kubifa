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
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Protocol

from app.sessions.domain.entities.voucher_usage import (
    ClosedUsage,
    OpenUsage,
    VoucherUsageSnapshot,
)
from app.sessions.domain.services.usage import (
    canonical_usage_mac,
    merge_open_usage,
    split_open_usage,
    usage_totals,
)
from app.shared.clock import utcnow
from app.shared.units import GIGABYTE_BYTES

_GB_QUANT = Decimal("0.01")


def _positive_gb(value: Any) -> Decimal | None:
    """Parse a stored GB limit, preserving decimals (e.g. 7.7, 8.2)."""
    if value is None:
        return None
    try:
        gb = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not gb.is_finite() or gb <= 0:
        return None
    return gb


def _gb_limit_bytes(value: Any) -> int | None:
    gb = _positive_gb(value)
    if gb is None:
        return None
    return int(gb * GIGABYTE_BYTES)


def _bytes_to_gb(value: int | None) -> float | None:
    if value is None:
        return None
    gb = (Decimal(max(0, int(value))) / Decimal(GIGABYTE_BYTES)).quantize(
        _GB_QUANT, rounding=ROUND_HALF_UP
    )
    return float(gb)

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
    # Decimal GB values so 7.7 GB plans are not truncated to 7 GB.
    data_limit_gb: float | None = None
    data_limit_bytes: int | None = None
    bytes_used: int = 0
    bytes_remaining: int | None = None
    remaining_bytes: int | None = None
    data_used_gb: float = 0.0
    data_remaining_gb: float | None = None
    plan_name: str | None = None
    branch_slug: str | None = None
    portal_key: str | None = None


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

        snapshot = _snapshot_for_row(row)
        open_totals = merge_open_usage(snapshot.open_by_mac.values())
        current_open, other_open = split_open_usage(snapshot, live_mac)
        allowance = _allowance_seconds(row["billing_cycle"], row["duration"])
        live_uptime = int(live_state.get("uptime_seconds") or 0)
        closed_seconds = max(0, int(snapshot.closed.seconds or 0))
        if live_active:
            used = (
                closed_seconds
                + live_uptime
                + max(0, int(other_open.seconds or 0))
            )
        else:
            used = closed_seconds + max(0, int(open_totals.seconds or 0))
        if used <= 0:
            used = _fallback_used_seconds(
                row, snapshot, open_totals, now
            )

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
        # Canonical formula shared with admin Live Sessions and voucher
        # enforcement: completed RADIUS accounting + current connection's
        # max(router counters, open interim row) + other devices' open rows.
        live_by_mac: dict[str, tuple[int, int]] = {}
        live_key = canonical_usage_mac(live_mac)
        if live_active and live_key:
            live_by_mac[live_key] = (live_bytes_in, live_bytes_out)
        totals = usage_totals(
            snapshot,
            current_mac=live_mac,
            live_by_mac=live_by_mac,
        )
        bytes_in, bytes_out = totals.bytes_in, totals.bytes_out
        data_limit_gb = _positive_gb(row.get("data_limit_gb"))
        cap_bytes = _gb_limit_bytes(data_limit_gb)
        used_bytes = max(0, bytes_in) + max(0, bytes_out)
        remaining_bytes = (
            max(0, cap_bytes - used_bytes) if cap_bytes is not None else None
        )
        used_gb = _bytes_to_gb(used_bytes) or 0.0
        remaining_gb = _bytes_to_gb(remaining_bytes)
        limit_gb_float = float(data_limit_gb) if data_limit_gb is not None else None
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
            else current_open.client_ip
            or open_totals.client_ip
            or snapshot.closed.client_ip
        )
        return CustomerSessionDTO(
            status=status,
            branch_id=row.get("branch_id"),
            branch_name=row.get("branch_name"),
            branch_location=row.get("branch_location"),
            branch_slug=row.get("branch_slug"),
            portal_key=row.get("portal_key"),
            voucher_code=None if hidden else _mask_code(row.get("code")),
            billing=_billing_label(row["billing_cycle"], row["duration"]),
            max_devices=row.get("max_devices"),
            started_at=row.get("used_at")
            or snapshot.closed.started_at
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
            data_limit_gb=limit_gb_float,
            data_limit_bytes=cap_bytes,
            bytes_used=used_bytes,
            bytes_remaining=remaining_bytes,
            remaining_bytes=remaining_bytes,
            data_used_gb=used_gb,
            data_remaining_gb=remaining_gb,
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
        data_limit_gb=None,
        data_limit_bytes=None,
        bytes_used=0,
        bytes_remaining=None,
        remaining_bytes=None,
        data_used_gb=0.0,
        data_remaining_gb=None,
    )


def _allowance_seconds(billing_cycle: str, duration: int) -> int:
    unit = _SECONDS_PER_HOUR if str(billing_cycle).upper() == "HOURS" else _SECONDS_PER_DAY
    return int(duration) * unit


def _snapshot_for_row(row: dict[str, Any]) -> VoucherUsageSnapshot:
    """Use the canonical snapshot; fall back to legacy acct/open keys."""
    snapshot = row.get("usage")
    if isinstance(snapshot, VoucherUsageSnapshot):
        return snapshot
    return _legacy_snapshot(row)


def _legacy_snapshot(row: dict[str, Any]) -> VoucherUsageSnapshot:
    acct = row.get("acct") or {}
    closed = ClosedUsage(
        bytes_in=int(acct.get("acctinputoctets") or 0),
        bytes_out=int(acct.get("acctoutputoctets") or 0),
        seconds=int(acct.get("acctsessiontime") or 0),
        started_at=_as_datetime(acct.get("acctstarttime")),
        stopped_at=_as_datetime(acct.get("acctstoptime")),
        client_ip=str(acct.get("framedipaddress") or "").strip() or None,
    )
    grouped: dict[str, list[OpenUsage]] = {}
    for raw in row.get("open_acct") or []:
        if not isinstance(raw, dict):
            continue
        mac = canonical_usage_mac(raw.get("callingstationid"))
        row_started = _as_datetime(raw.get("acctstarttime"))
        row_latest = _as_datetime(raw.get("acctupdatetime")) or row_started
        grouped.setdefault(mac, []).append(
            OpenUsage(
                mac=mac,
                bytes_in=int(raw.get("acctinputoctets") or 0),
                bytes_out=int(raw.get("acctoutputoctets") or 0),
                seconds=int(raw.get("acctsessiontime") or 0),
                started_at=row_started,
                latest_at=row_latest,
                client_ip=(
                    str(raw.get("framedipaddress") or "").strip() or None
                ),
                nas_ip=(
                    str(raw.get("nasipaddress") or "").strip() or None
                ),
            )
        )
    return VoucherUsageSnapshot(
        closed=closed,
        open_by_mac={
            mac: merge_open_usage(items)
            for mac, items in grouped.items()
        },
    )


def _fallback_used_seconds(
    row: dict[str, Any],
    snapshot: VoucherUsageSnapshot,
    open_totals: OpenUsage,
    now: datetime,
) -> int:
    start = (
        snapshot.closed.started_at
        or open_totals.started_at
        or row.get("used_at")
    )
    start = _as_datetime(start)
    if start is None:
        return 0
    return max(0, int((now - _naive_utc(start)).total_seconds()))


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
