"""Infrastructure hardware attached under a branch's MikroTik router.

The existing `Device` aggregate is the root router of a branch (full MikroTik
credentials, RADIUS NAS registration, 7-step health gate). This aggregate models
the downstream hardware linked to that router: managed/unmanaged switches,
outdoor access points and point-to-point radios.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from ipaddress import ip_address
from uuid import uuid4

from app.devices.domain.exceptions import InvalidDevice

DEVICE_TYPE_MIKROTIK_HAP_AX3 = "mikrotik_hap_ax3"
DEVICE_TYPE_CUDY_AX3000_OUTDOOR_AP = "cudy_ax3000_outdoor_ap"
DEVICE_TYPE_CUDY_8PORT_MANAGED_SWITCH = "cudy_8port_managed_switch"
DEVICE_TYPE_UNMANAGED_SWITCH = "unmanaged_switch"
DEVICE_TYPE_POINT_TO_POINT = "point_to_point"

DEVICE_TYPE_LABELS: dict[str, str] = {
    DEVICE_TYPE_MIKROTIK_HAP_AX3: "MikroTik hAP ax3",
    DEVICE_TYPE_CUDY_AX3000_OUTDOOR_AP: "Cudy AX3000 Outdoor AP",
    DEVICE_TYPE_CUDY_8PORT_MANAGED_SWITCH: "Cudy 8-Port Managed Switch",
    DEVICE_TYPE_UNMANAGED_SWITCH: "Unmanaged Switch",
    DEVICE_TYPE_POINT_TO_POINT: "Point-to-Point",
}
DEVICE_TYPES: frozenset[str] = frozenset(DEVICE_TYPE_LABELS)

ONLINE = "ONLINE"
OFFLINE = "OFFLINE"
UNKNOWN = "UNKNOWN"
STATUSES: frozenset[str] = frozenset({ONLINE, OFFLINE, UNKNOWN})

PARENT_KIND_ROUTER = "router"
PARENT_KIND_INFRASTRUCTURE = "infrastructure"
PARENT_KINDS: frozenset[str] = frozenset(
    {PARENT_KIND_ROUTER, PARENT_KIND_INFRASTRUCTURE}
)

_MAX_NAME_LENGTH = 128
_PUBLIC_ID_RE = re.compile(r"^[a-z0-9_]{4,32}$")


@dataclass(slots=True)
class InfrastructureDevice:
    id: int | None
    branch_id: int
    name: str
    device_type: str
    public_id: str = ""
    static_ip: str | None = None
    parent_router_id: int | None = None
    parent_infra_device_id: int | None = None
    status: str = UNKNOWN
    latency_ms: int | None = None
    last_check: datetime | None = None
    branch_name: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.name = (self.name or "").strip()
        self.device_type = (self.device_type or "").strip().lower()
        self.status = (self.status or UNKNOWN).strip().upper()
        raw_ip = (self.static_ip or "").strip()
        self.static_ip = raw_ip or None
        self.public_id = _normalise_public_id(self.public_id)
        self._validate()

    def _validate(self) -> None:
        if not self.name:
            raise InvalidDevice("Device name is required.")
        if len(self.name) > _MAX_NAME_LENGTH:
            raise InvalidDevice(
                f"Device name must be at most {_MAX_NAME_LENGTH} characters."
            )
        if self.device_type not in DEVICE_TYPES:
            raise InvalidDevice(
                "Device type must be one of: " + ", ".join(sorted(DEVICE_TYPES)) + "."
            )
        if not _PUBLIC_ID_RE.match(self.public_id):
            raise InvalidDevice("Infrastructure public id is invalid.")
        if self.status not in STATUSES:
            raise InvalidDevice(
                "Status must be one of: " + ", ".join(sorted(STATUSES)) + "."
            )
        if self.latency_ms is not None and self.latency_ms < 0:
            raise InvalidDevice("Latency cannot be negative.")

        if self.static_ip is not None:
            try:
                parsed = ip_address(self.static_ip)
            except ValueError as exc:
                raise InvalidDevice("Static IP must be a valid IP address.") from exc
            if parsed.version != 4:
                raise InvalidDevice("Static IP must be an IPv4 address.")
            self.static_ip = str(parsed)
        elif not self.is_unmanaged:
            raise InvalidDevice(
                "A static IP from the reserved pool is required for this device type."
            )

        has_router_parent = self.parent_router_id is not None
        has_infra_parent = self.parent_infra_device_id is not None
        if has_router_parent == has_infra_parent:
            raise InvalidDevice("Select exactly one parent device.")

    @property
    def device_type_label(self) -> str:
        return DEVICE_TYPE_LABELS.get(self.device_type, self.device_type)

    @property
    def is_unmanaged(self) -> bool:
        return self.device_type == DEVICE_TYPE_UNMANAGED_SWITCH

    @property
    def is_pingable(self) -> bool:
        return not self.is_unmanaged

    @property
    def parent_kind(self) -> str:
        return (
            PARENT_KIND_ROUTER
            if self.parent_router_id is not None
            else PARENT_KIND_INFRASTRUCTURE
        )

    @property
    def parent_id(self) -> int | None:
        return (
            self.parent_router_id
            if self.parent_router_id is not None
            else self.parent_infra_device_id
        )

    @property
    def parent_key(self) -> str | None:
        if self.parent_router_id is not None:
            return f"router:{self.parent_router_id}"
        if self.parent_infra_device_id is not None:
            return f"infra:{self.parent_infra_device_id}"
        return None

    @property
    def key(self) -> str:
        return f"infra:{self.id}"


def _normalise_public_id(value: str | None) -> str:
    candidate = (value or "").strip().lower()
    return candidate or uuid4().hex
