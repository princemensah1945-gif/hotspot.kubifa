"""Branch aggregate root.

A branch is a physical hotspot site: it owns a MikroTik/NAS endpoint, a
capacity and the plans sold there.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from ipaddress import ip_address
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.branches.domain.exceptions import InvalidBranch

_MAX_NAME_LENGTH = 128
# Mirrors the device status vocabulary: the branch registry shows the status of
# the router registered for it, and UNREACHABLE is a distinct device state.
_DEVICE_STATUSES = {"ACTIVE", "INACTIVE", "UNREACHABLE", "UNKNOWN"}


@dataclass(slots=True)
class Branch:
    id: int | None
    name: str
    location: str
    timezone: str = "UTC"
    # Populated by the device; None means "not known yet".
    device_ip: str | None = None
    max_clients: int | None = None
    device_status: str = "UNKNOWN"
    is_active: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.name = (self.name or "").strip()
        self.location = (self.location or "").strip()
        self.timezone = (self.timezone or "UTC").strip()
        self._validate()

    def _validate(self) -> None:
        if not self.name:
            raise InvalidBranch("Branch name is required.")
        if len(self.name) > _MAX_NAME_LENGTH:
            raise InvalidBranch(
                f"Branch name must be at most {_MAX_NAME_LENGTH} characters."
            )
        if not self.location:
            raise InvalidBranch("Location is required.")
        if self.max_clients is not None and self.max_clients < 0:
            raise InvalidBranch("Capacity cannot be negative.")
        if self.device_status not in _DEVICE_STATUSES:
            raise InvalidBranch(
                "Device status must be ACTIVE, INACTIVE, UNREACHABLE or UNKNOWN."
            )

        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise InvalidBranch(f"Unknown timezone {self.timezone!r}.") from exc

        if self.device_ip is not None:
            try:
                self.device_ip = str(ip_address(self.device_ip.strip()))
            except ValueError as exc:
                raise InvalidBranch("Device IP must be a valid IP address.") from exc

    # ------------------------------------------------------------ behaviour --
    def change(self, **changes: object) -> "Branch":
        return replace(self, **changes)

    def deactivate(self) -> None:
        self.is_active = False

    def activate(self) -> None:
        self.is_active = True
