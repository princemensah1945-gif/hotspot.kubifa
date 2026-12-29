"""Shared byte-usage math for every surface that shows customer data usage.

Both the customer `/status` page (`GetCustomerSessionHandler`) and the admin
Live Sessions table (`_data_used_bytes`) must agree byte-for-byte:

* completed sessions come from RADIUS accounting (`acctstoptime NOT NULL`);
* the current connection's bytes come from the router's live counters *and*
  its still-open accounting row — the router counters can lag behind the last
  interim accounting update, so take the larger of the two per direction.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from app.sessions.domain.entities.live_session import normalise_mac
from app.sessions.domain.entities.voucher_usage import (
    OpenUsage,
    VoucherUsageSnapshot,
)


@dataclass(frozen=True, slots=True)
class UsageTotals:
    """Voucher usage in bytes, split by upload/download direction."""

    bytes_in: int = 0
    bytes_out: int = 0

    @property
    def bytes_used(self) -> int:
        return max(0, self.bytes_in) + max(0, self.bytes_out)


def canonical_usage_mac(value: str | None) -> str:
    """Canonical MAC key for usage maps; empty/invalid values become ''."""
    if value is None:
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    normalised = normalise_mac(raw)
    return normalised or raw.upper()


def _comparable(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def merge_open_usage(rows: Iterable[OpenUsage]) -> OpenUsage:
    """Aggregate several open accounting rows into one per-direction sum."""
    bytes_in = 0
    bytes_out = 0
    seconds = 0
    started_at: datetime | None = None
    latest_at: datetime | None = None
    client_ip: str | None = None
    nas_ip: str | None = None
    mac = ""
    for row in rows:
        bytes_in += max(0, int(row.bytes_in or 0))
        bytes_out += max(0, int(row.bytes_out or 0))
        seconds += max(0, int(row.seconds or 0))
        if row.mac and not mac:
            mac = row.mac
        if row.started_at is not None and (
            started_at is None
            or _comparable(row.started_at) < _comparable(started_at)
        ):
            started_at = row.started_at
        row_latest = row.latest_at or row.started_at
        if row_latest is not None and (
            latest_at is None
            or _comparable(row_latest) > _comparable(latest_at)
        ):
            latest_at = row_latest
        if client_ip is None and row.client_ip:
            client_ip = row.client_ip
        if nas_ip is None and row.nas_ip:
            nas_ip = row.nas_ip
    return OpenUsage(
        mac=mac,
        bytes_in=bytes_in,
        bytes_out=bytes_out,
        seconds=seconds,
        started_at=started_at,
        latest_at=latest_at,
        client_ip=client_ip,
        nas_ip=nas_ip,
    )


def _open_rows_by_mac(
    snapshot: VoucherUsageSnapshot,
) -> dict[str, list[OpenUsage]]:
    grouped: dict[str, list[OpenUsage]] = {}
    for raw_key, row in snapshot.open_by_mac.items():
        key = canonical_usage_mac(raw_key) or canonical_usage_mac(row.mac)
        grouped.setdefault(key, []).append(row)
    return grouped


def split_open_usage(
    snapshot: VoucherUsageSnapshot, current_mac: str | None
) -> tuple[OpenUsage, OpenUsage]:
    """Split open accounting into current-connection and other-device rows.

    Rows for the focused MAC and rows without a Calling-Station-Id belong to
    the current connection; every other MAC is another device on the voucher.
    """
    wanted = canonical_usage_mac(current_mac)
    grouped = _open_rows_by_mac(snapshot)
    if not wanted:
        return (
            merge_open_usage(grouped.get("", [])),
            merge_open_usage(
                row
                for key, rows in grouped.items()
                if key
                for row in rows
            ),
        )
    current_rows = [*grouped.get(wanted, []), *grouped.get("", [])]
    other_rows = [
        row
        for key, rows in grouped.items()
        if key and key != wanted
        for row in rows
    ]
    return merge_open_usage(current_rows), merge_open_usage(other_rows)


def usage_totals(
    snapshot: VoucherUsageSnapshot,
    *,
    current_mac: str | None = None,
    live_by_mac: Mapping[str, tuple[int, int]] | None = None,
) -> UsageTotals:
    """Canonical voucher usage: closed + current max + other devices' open.

    For a focused connection:
        total_dir = closed_dir
                  + max(open_current_mac_dir, router_live_dir)
                  + other_devices_open_dir
    The router counters and the open interim row describe the same session, so
    they are never summed. When no MAC is supplied (enforcement sweeps that
    evaluate the whole voucher), every device contributes
    `max(open_by_mac, live_by_mac)` and anonymous open rows are added once.
    """
    live: dict[str, tuple[int, int]] = {}
    for raw_key, pair in (live_by_mac or {}).items():
        key = canonical_usage_mac(raw_key)
        if not key:
            continue
        bytes_in, bytes_out = pair
        live[key] = (
            max(0, int(bytes_in or 0)),
            max(0, int(bytes_out or 0)),
        )

    wanted = canonical_usage_mac(current_mac)
    grouped = _open_rows_by_mac(snapshot)
    total_in = max(0, int(snapshot.closed.bytes_in or 0))
    total_out = max(0, int(snapshot.closed.bytes_out or 0))

    if wanted:
        current_open = merge_open_usage(
            [*grouped.get(wanted, []), *grouped.get("", [])]
        )
        live_in, live_out = live.get(wanted, (0, 0))
        add_in, add_out = current_session_bytes(
            open_in=current_open.bytes_in,
            open_out=current_open.bytes_out,
            live_in=live_in,
            live_out=live_out,
        )
        total_in += add_in
        total_out += add_out
        accounted: set[str] = {wanted, ""}
    else:
        accounted = {""}
        anonymous = merge_open_usage(grouped.get("", []))
        total_in += anonymous.bytes_in
        total_out += anonymous.bytes_out

    for mac in (set(grouped) | set(live)) - accounted:
        open_total = merge_open_usage(grouped.get(mac, []))
        live_in, live_out = live.get(mac, (0, 0))
        add_in, add_out = current_session_bytes(
            open_in=open_total.bytes_in,
            open_out=open_total.bytes_out,
            live_in=live_in,
            live_out=live_out,
        )
        total_in += add_in
        total_out += add_out

    return UsageTotals(bytes_in=total_in, bytes_out=total_out)


def usage_seconds(snapshot: VoucherUsageSnapshot) -> int:
    """Total accounted seconds (completed + still-open sessions)."""
    total = max(0, int(snapshot.closed.seconds or 0))
    for row in snapshot.open_by_mac.values():
        total += max(0, int(row.seconds or 0))
    return total


def latest_open_nas_ip(snapshot: VoucherUsageSnapshot) -> str | None:
    """NAS IP of the most recently updated open session, if any."""
    best: str | None = None
    best_at: datetime | None = None
    for row in snapshot.open_by_mac.values():
        if not row.nas_ip:
            continue
        latest = row.latest_at or row.started_at
        if best is None or (
            latest is not None
            and (
                best_at is None
                or _comparable(latest) > _comparable(best_at)
            )
        ):
            best = row.nas_ip
            best_at = latest
    return best


def current_session_bytes(
    *,
    open_in: int = 0,
    open_out: int = 0,
    live_in: int = 0,
    live_out: int = 0,
) -> tuple[int, int]:
    """(upload, download) bytes for the current connection.

    RouterOS `/ip/hotspot/active` counters and the open `radacct` interim row
    describe the *same* session, so they must never be summed - take the max
    per direction so neither source's lag can under-report usage.
    """
    upload = max(max(0, int(open_in or 0)), max(0, int(live_in or 0)))
    download = max(max(0, int(open_out or 0)), max(0, int(live_out or 0)))
    return upload, download


def total_usage_bytes(
    *,
    closed_in: int = 0,
    closed_out: int = 0,
    open_in: int = 0,
    open_out: int = 0,
    live_in: int = 0,
    live_out: int = 0,
    other_open_in: int = 0,
    other_open_out: int = 0,
) -> tuple[int, int]:
    """Total (upload, download) for a voucher.

    completed accounting + other devices' open accounting + the current
    connection's max(open row, router counters).
    """
    current_in, current_out = current_session_bytes(
        open_in=open_in,
        open_out=open_out,
        live_in=live_in,
        live_out=live_out,
    )
    upload = max(0, int(closed_in or 0)) + current_in + max(
        0, int(other_open_in or 0)
    )
    download = max(0, int(closed_out or 0)) + current_out + max(
        0, int(other_open_out or 0)
    )
    return upload, download
