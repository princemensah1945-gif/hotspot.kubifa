"""Persistence port for the voucher/plan projection and RADIUS cleanup.

Live session data itself lives on the routers. This port only covers the two
database concerns the context owns:

  1. resolving a MAC to the voucher + plan it belongs to, and
  2. clearing the FreeRADIUS credentials when an admin resets a session.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, Sequence

from app.sessions.domain.entities.voucher_usage import VoucherUsageSnapshot


@dataclass(frozen=True, slots=True)
class VoucherLookup:
    """The voucher/plan details a connected MAC is bound to."""

    voucher_id: int
    code: str
    hidden_username: str
    plan_id: int
    plan_name: str | None
    mac_address: str | None
    status: str
    used_at: datetime | None
    #: End of the paid window (voucher `expires_at`), used for the countdown.
    expires_at: datetime | None = None
    #: Plan snapshot: usage duration and cycle (e.g. 12 HOURS).
    duration: int | None = None
    billing_cycle: str | None = None
    #: Plan snapshot: calendar-day hard expiry.
    expiry_days: int | None = None
    #: Accounting seconds consumed by completed sessions for this username.
    used_seconds: int = 0
    #: Octets consumed by completed sessions (in = upload, out = download).
    used_bytes_in: int = 0
    used_bytes_out: int = 0
    #: Still-open accounting for this MAC's current connection.
    open_bytes_in: int = 0
    open_bytes_out: int = 0
    #: Canonical RADIUS snapshot (single source of truth for byte usage).
    usage_snapshot: VoucherUsageSnapshot | None = None
    #: Plan snapshot: data cap in GB, decimals allowed (null = unlimited).
    data_limit_gb: float | None = None
    #: Plan snapshot: FUP configured on the voucher.
    fup_enabled: bool = False
    #: Set when the FUP sweep throttled this voucher's RADIUS speeds.
    fup_throttled_at: datetime | None = None


class SessionRepository(Protocol):
    def find_voucher_by_mac(self, mac: str) -> VoucherLookup | None:
        """Return the most recently used voucher bound to `mac`, if any."""
        ...

    def find_vouchers_by_macs(
        self, macs: Sequence[str]
    ) -> dict[str, VoucherLookup]:
        """Batch variant: canonical MAC -> voucher lookup."""
        ...

    def delete_radius_credentials(self, username: str) -> int:
        """Remove `radcheck`, `radreply` and `radusergroup` rows for `username`.

        Returns the number of deleted rows so callers can report whether a
        RADIUS credential actually existed.
        """
        ...
