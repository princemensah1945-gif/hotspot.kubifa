"""Customer-facing session summary for the public portal.

The hotspot customer's browser never talks to the router for this page: after
login the NAS drops it on `/b/<branch>/session?mac=...`, and this query answers
"what am I paying for and how much is left?" from our own tables:

  * `vouchers`   - the plan snapshot (duration, cycle, device limit, expiry)
  * `radacct`    - what FreeRADIUS accounting saw (seconds, bytes)
  * `radreply`   - the Session-Timeout that caps the session (not needed here:
                   `vouchers.duration` is the same allowance the hotspot got)

The handler receives a reader rather than a session so the Sessions context
stays free of SQLAlchemy in its application layer.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from app.shared.clock import utcnow

ACTIVE = "ACTIVE"
EXPIRED = "EXPIRED"
NOT_FOUND = "NOT_FOUND"

_SECONDS_PER_HOUR = 3600
_SECONDS_PER_DAY = 86_400


class CustomerSessionReader(Protocol):
    """Return the newest used voucher for a MAC plus its accounting row."""

    def read(self, mac_address: str) -> dict[str, Any] | None: ...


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


class GetCustomerSessionHandler:
    def __init__(
        self,
        *,
        reader: CustomerSessionReader,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._reader = reader
        self._clock = clock

    def handle(self, mac_address: str) -> CustomerSessionDTO:
        row = self._reader.read(mac_address)
        if row is None:
            return _not_found()

        now = self._clock()
        allowance = _allowance_seconds(row["billing_cycle"], row["duration"])
        used = _used_seconds(row, now)
        remaining = max(0, allowance - used) if allowance else None

        expires_at = row.get("expires_at")
        expired = expires_at is not None and now >= expires_at

        acct = row.get("acct") or {}
        return CustomerSessionDTO(
            status=EXPIRED if expired else ACTIVE,
            branch_id=row.get("branch_id"),
            voucher_code=_format_code(row.get("code")),
            billing=_billing_label(row["billing_cycle"], row["duration"]),
            max_devices=row.get("max_devices"),
            started_at=row.get("used_at") or acct.get("acctstarttime"),
            expires_at=expires_at,
            used_seconds=used,
            remaining_seconds=remaining,
            allowance_seconds=allowance,
            bytes_in=int(acct.get("acctinputoctets") or 0),
            bytes_out=int(acct.get("acctoutputoctets") or 0),
            client_ip=acct.get("framedipaddress"),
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
    )


def _allowance_seconds(billing_cycle: str, duration: int) -> int:
    unit = _SECONDS_PER_HOUR if str(billing_cycle).upper() == "HOURS" else _SECONDS_PER_DAY
    return int(duration) * unit


def _used_seconds(row: dict[str, Any], now: datetime) -> int:
    """Accounting is authoritative; fall back to the redemption timestamp."""
    acct = row.get("acct") or {}
    acct_seconds = int(acct.get("acctsessiontime") or 0)
    if acct_seconds > 0:
        return acct_seconds

    start = acct.get("acctstarttime") or row.get("used_at")
    if start is None:
        return 0
    return max(0, int((now - start).total_seconds()))


def _billing_label(billing_cycle: str, duration: int) -> str:
    unit = "hour" if str(billing_cycle).upper() == "HOURS" else "day"
    return f"{duration} {unit}" + ("" if duration == 1 else "s")


def _format_code(code: str | None) -> str | None:
    """`XXXX-XXXX-XXXX-YYYYY` for display; the stored value has no separators."""
    if not code:
        return None
    head, tail = code[:12], code[12:]
    groups = [head[i : i + 4] for i in range(0, len(head), 4)]
    if tail:
        groups.append(tail)
    return "-".join(groups)
