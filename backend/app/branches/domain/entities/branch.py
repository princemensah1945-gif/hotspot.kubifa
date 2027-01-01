"""Branch aggregate root.

A branch is a physical hotspot site: it owns a MikroTik/NAS endpoint, a
capacity and the plans sold there.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from ipaddress import ip_address, ip_network
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.branches.domain.exceptions import InvalidBranch
from app.branches.domain.services.portal_identity import (
    generate_portal_key,
    slugify_branch_name,
)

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
    # Legacy manual field (kept for DB compatibility); the UI/API now exposes
    # the device-derived `hotspot_subnets` list instead.
    subnet: str | None = None
    # Auto-detected from the branch router's hotspot servers.
    hotspot_subnets: list[str] = field(default_factory=list)
    # Populated by the device; None means "not known yet".
    device_ip: str | None = None
    max_clients: int | None = None
    # Real WAN/backhaul capacity (Mbps). Used to validate plan speeds and to
    # size the aggregate PCQ queue on the branch router.
    upload_capacity_mbps: float | None = None
    download_capacity_mbps: float | None = None
    # Per-branch PCQ queue types on the router (Mbps per user; 0 = no
    # per-user PCQ cap, the branch queue only shares the backhaul fairly).
    pcq_download_rate: float = 0
    pcq_upload_rate: float = 0
    # Total PCQ buffer in KiB (50 KiB per expected concurrent user).
    pcq_total_limit_kib: int = 15_000
    device_status: str = "UNKNOWN"
    is_active: bool = True
    # Public portal path identity: /<branch_slug>/<portal_key>.
    branch_slug: str = ""
    portal_key: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None
    # Projection of the branch's FREE_TRIAL plan; not persisted on `branches`.
    free_trial_status: str = "UNKNOWN"
    free_trial_claims: int | None = None
    free_trial_daily_cap: int | None = None

    def __post_init__(self) -> None:
        self.name = (self.name or "").strip()
        raw_subnet = (self.subnet or "").strip()
        self.subnet = raw_subnet or None
        self.location = (self.location or "").strip()
        self.timezone = (self.timezone or "UTC").strip()
        self.branch_slug = (
            slugify_branch_name(self.branch_slug)
            if (self.branch_slug or "").strip()
            else None
        )
        if not self.branch_slug:
            self.branch_slug = slugify_branch_name(self.name)
        self.portal_key = (self.portal_key or "").strip().lower()
        if not self.portal_key:
            self.portal_key = generate_portal_key()
        self.hotspot_subnets = [
            str(item).strip()
            for item in (self.hotspot_subnets or [])
            if str(item).strip()
        ]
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
        for label, value in (
            ("Upload", self.upload_capacity_mbps),
            ("Download", self.download_capacity_mbps),
        ):
            if value is not None and not 0 < float(value) <= 100_000:
                raise InvalidBranch(
                    f"{label} capacity must be greater than 0 and at most "
                    "100,000 Mbps."
                )
        for label, rate in (
            ("PCQ download", self.pcq_download_rate),
            ("PCQ upload", self.pcq_upload_rate),
        ):
            if not 0 <= float(rate) <= 100_000:
                raise InvalidBranch(
                    f"{label} rate must be between 0 and 100,000 Mbps."
                )
        if not 1 <= int(self.pcq_total_limit_kib) <= 1_000_000:
            raise InvalidBranch(
                "PCQ total buffer must be between 1 and 1,000,000 KiB."
            )
        if self.device_status not in _DEVICE_STATUSES:
            raise InvalidBranch(
                "Device status must be ACTIVE, INACTIVE, UNREACHABLE or UNKNOWN."
            )
        if len(self.branch_slug) > 64:
            raise InvalidBranch("Branch portal slug must be at most 64 characters.")
        if len(self.portal_key) != 32 or not self.portal_key.isalnum():
            raise InvalidBranch("Portal key must be 32 alphanumeric characters.")

        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise InvalidBranch(f"Unknown timezone {self.timezone!r}.") from exc

        if self.subnet is not None:
            try:
                network = ip_network(self.subnet, strict=False)
            except ValueError as exc:
                raise InvalidBranch(
                    "Subnet must be a valid IPv4 CIDR (e.g. 192.168.88.0/24)."
                ) from exc
            if network.version != 4:
                raise InvalidBranch(
                    "Subnet must be a valid IPv4 CIDR (e.g. 192.168.88.0/24)."
                )
            self.subnet = str(network)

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

    @property
    def portal_token(self) -> str:
        """Backward-compatible alias for the 32-character portal key."""
        return self.portal_key
