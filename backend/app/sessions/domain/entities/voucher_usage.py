"""Canonical voucher-usage value objects.

Every surface that reports voucher data usage (admin Live Sessions, customer
`/status`, FUP/data-cap enforcement, provisioning remaining bytes) consumes
these objects through `app.sessions.application.usage.VoucherUsageService`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Mapping


@dataclass(frozen=True, slots=True)
class OpenUsage:
    """Still-open `radacct` interim usage for one Calling-Station-Id."""

    mac: str = ""
    bytes_in: int = 0
    bytes_out: int = 0
    seconds: int = 0
    started_at: datetime | None = None
    latest_at: datetime | None = None
    client_ip: str | None = None
    nas_ip: str | None = None


@dataclass(frozen=True, slots=True)
class ClosedUsage:
    """Completed (`acctstoptime IS NOT NULL`) session totals."""

    bytes_in: int = 0
    bytes_out: int = 0
    seconds: int = 0
    started_at: datetime | None = None
    stopped_at: datetime | None = None
    client_ip: str | None = None


@dataclass(frozen=True, slots=True)
class VoucherUsageSnapshot:
    """One voucher's complete RADIUS accounting picture."""

    voucher_id: int | None = None
    #: All resolved RADIUS identities queried for this voucher.
    usernames: tuple[str, ...] = ()
    closed: ClosedUsage = field(default_factory=ClosedUsage)
    #: Open interim rows keyed by canonical Calling-Station-Id ("" if absent).
    open_by_mac: Mapping[str, OpenUsage] = field(default_factory=dict)
