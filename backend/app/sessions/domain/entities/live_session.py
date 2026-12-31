"""Live hotspot session entity and state vocabulary.

A `LiveSession` is a denormalised, read-only projection: it is assembled from
the router (active sessions / DHCP leases / ip-bindings) and enriched with the
voucher + plan the MAC is bound to. Nothing here is persisted - the router is
the source of truth.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Final

# --- states ---------------------------------------------------------------- #
ACTIVE: Final = "ACTIVE"  # logged in through the hotspot and passing traffic
IDLE: Final = "IDLE"  # logged in but no traffic since the counters were read
CONNECTED: Final = "CONNECTED"  # DHCP lease, no hotspot login yet
BYPASSED: Final = "BYPASSED"  # ip-binding type=bypassed (no login required)
BANNED: Final = "BANNED"  # ip-binding type=blocked

# RouterOS `/ip/hotspot/ip-binding` type values we manage.
BINDING_BYPASSED: Final = "bypassed"
BINDING_BLOCKED: Final = "blocked"
BINDING_TYPES: Final = frozenset({BINDING_BYPASSED, BINDING_BLOCKED})

SESSION_STATES: Final = frozenset({ACTIVE, IDLE, CONNECTED, BYPASSED, BANNED})

# Lower rank sorts first in the dashboard: paying/active users on top.
STATE_ORDER: Final = {
    ACTIVE: 0,
    IDLE: 1,
    CONNECTED: 2,
    BYPASSED: 3,
    BANNED: 4,
}

STATE_LABELS: Final = {
    ACTIVE: "Active",
    IDLE: "Idle",
    CONNECTED: "No Login",
    BYPASSED: "Bypassed",
    BANNED: "Banned",
}

_MAC_RE = re.compile(r"^[0-9A-F]{2}(?::[0-9A-F]{2}){5}$")


def normalise_mac(value: str | None) -> str | None:
    """Return the canonical `AA:BB:CC:DD:EE:FF` form, or None if invalid."""
    if not value:
        return None
    cleaned = value.strip().replace("-", ":").replace(".", ":").upper()
    if not _MAC_RE.match(cleaned):
        return None
    return cleaned


@dataclass(frozen=True, slots=True)
class LiveSession:
    """One device as it currently appears on a router."""

    mac: str
    device_id: int
    host_ip: str
    branch_name: str | None
    branch_id: int | None
    ip: str | None
    hostname: str | None
    username: str | None
    connected: str | None
    bytes_in: int
    bytes_out: int
    state: str
    plan_id: int | None
    plan_name: str | None
    voucher_code: str | None
    #: End of the paid window; null for bypassed/no-login devices.
    expires_at: datetime | None
    active_id: str | None
    binding_id: str | None
    duration: int | None = None
    billing_cycle: str | None = None
    expiry_days: int | None = None
    allowance_seconds: int | None = None
    remaining_seconds: int | None = None
    total_bytes_in: int = 0
    total_bytes_out: int = 0
    data_limit_gb: float | None = None
    fup_enabled: bool = False
    fup_throttled_at: datetime | None = None
    comment: str | None = None

    def __post_init__(self) -> None:
        if self.mac:
            canonical = normalise_mac(self.mac)
            if canonical is None:
                raise ValueError(f"Invalid MAC address: {self.mac!r}")
            object.__setattr__(self, "mac", canonical)
        if self.state not in SESSION_STATES:
            raise ValueError(f"Invalid session state: {self.state!r}")

    @property
    def display_name(self) -> str:
        return (
            self.hostname
            or self.username
            or (self.mac if self.mac else None)
            or self.comment
            or self.ip
            or "Bypassed device"
        )

    @property
    def total_bytes(self) -> int:
        return max(0, self.bytes_in) + max(0, self.bytes_out)

    # `bytes_in`/`bytes_out` are the CURRENT connection's router counters;
    # `total_bytes_in`/`total_bytes_out` are the voucher's data usage
    # (completed sessions + the current one). Every UI surface must render
    # these three, never the per-connection counters.
    @property
    def data_used_in(self) -> int:
        return max(0, self.total_bytes_in)

    @property
    def data_used_out(self) -> int:
        return max(0, self.total_bytes_out)

    @property
    def data_used_bytes(self) -> int:
        return self.data_used_in + self.data_used_out

    @property
    def is_online(self) -> bool:
        return self.state in {ACTIVE, IDLE, BYPASSED, CONNECTED}

    @property
    def can_kick(self) -> bool:
        return self.active_id is not None

    @property
    def fup_applied(self) -> bool:
        return bool(self.fup_enabled)

    @property
    def fup_throttled(self) -> bool:
        return self.fup_enabled and self.fup_throttled_at is not None

    @property
    def sort_key(self) -> tuple[int, str, str]:
        return (STATE_ORDER.get(self.state, 99), self.ip or "", self.mac)
