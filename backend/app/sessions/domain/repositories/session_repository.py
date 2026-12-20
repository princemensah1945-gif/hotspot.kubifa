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
