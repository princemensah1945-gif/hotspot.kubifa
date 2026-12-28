"""Voucher-to-device binding projection used by multi-device voucher sessions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

ACTIVE = "ACTIVE"
RELEASED = "RELEASED"
BINDING_STATES = frozenset({ACTIVE, RELEASED})

RELEASE_SWITCH = "SWITCH"
RELEASE_LOGOUT = "LOGOUT"
RELEASE_EXPIRED = "EXPIRED"
RELEASE_STALE = "STALE"
RELEASE_ADMIN = "ADMIN"
RELEASE_REASONS = frozenset(
    {
        RELEASE_SWITCH,
        RELEASE_LOGOUT,
        RELEASE_EXPIRED,
        RELEASE_STALE,
        RELEASE_ADMIN,
    }
)


@dataclass(slots=True)
class VoucherDeviceBinding:
    id: int | None
    voucher_id: int
    branch_id: int
    mac_address: str
    state: str = ACTIVE
    router_id: int | None = None
    ip_address: str | None = None
    bound_at: datetime | None = None
    released_at: datetime | None = None
    release_reason: str | None = None
    last_seen_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def is_active(self) -> bool:
        return str(self.state).upper() == ACTIVE
