"""Application DTOs for the Devices context.

DTOs are transport-neutral frozen dataclasses; the FastAPI layer validates them
into Pydantic response models. They never carry the device API password.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.devices.domain.entities.device import Device
from app.devices.domain.entities.infrastructure_device import InfrastructureDevice
from app.devices.domain.services.health_service import HealthReport, HealthStep


@dataclass(frozen=True, slots=True)
class DeviceDTO:
    id: int
    public_id: str
    branch_id: int
    branch_name: str | None
    host_ip: str
    api_port: int
    protocol: str
    os_version: str | None
    username: str
    capacity: int | None
    # Shared RADIUS secret. The admin needs it to configure the router's
    # RADIUS client, and this API is admin-only.
    nas_secret: str
    # Address currently used in the FreeRADIUS `nas` row.
    nas_address: str
    status: str
    radius_status: str
    last_check: datetime | None
    discovered_lan_ips: list[str]
    discovered_hotspot_addresses: list[str]
    discovered_services: list[dict[str, Any]]
    discovered_hotspot_subnets: list[dict[str, Any]]
    latency_ms: int | None
    created_at: datetime | None
    updated_at: datetime | None

    @classmethod
    def from_entity(cls, device: Device) -> "DeviceDTO":
        if device.id is None:
            raise ValueError("Device must be persisted before it can be returned.")
        return cls(
            id=device.id,
            public_id=device.public_id,
            branch_id=device.branch_id,
            branch_name=device.branch_name,
            host_ip=device.host_ip,
            api_port=device.api_port,
            protocol=device.protocol,
            os_version=device.os_version,
            username=device.username,
            capacity=device.capacity,
            nas_secret=device.nas_secret,
            nas_address=device.nas_address,
            status=device.status,
            radius_status=device.radius_status,
            last_check=device.last_check,
            discovered_lan_ips=list(device.discovered_lan_ips),
            discovered_hotspot_addresses=list(device.discovered_hotspot_addresses),
            discovered_services=list(device.discovered_services),
            discovered_hotspot_subnets=list(device.discovered_hotspot_subnets),
            latency_ms=device.latency_ms,
            created_at=device.created_at,
            updated_at=device.updated_at,
        )


@dataclass(frozen=True, slots=True)
class DeviceSummaryDTO:
    total: int
    active: int
    unreachable: int
    inactive: int


@dataclass(frozen=True, slots=True)
class DevicePage:
    items: list[DeviceDTO]
    total: int
    page: int
    page_size: int
    summary: DeviceSummaryDTO


@dataclass(frozen=True, slots=True)
class HealthStepDTO:
    step: int
    name: str
    ok: bool
    detail: str
    data: dict[str, Any]

    @classmethod
    def from_step(cls, step: HealthStep) -> "HealthStepDTO":
        return cls(
            step=step.step,
            name=step.name,
            ok=step.ok,
            detail=step.detail,
            data=dict(step.data),
        )


@dataclass(frozen=True, slots=True)
class HealthReportDTO:
    device_id: int | None
    host_ip: str
    status: str
    ok: bool
    checked_at: datetime
    passed_steps: int
    total_steps: int
    steps: list[HealthStepDTO]

    @classmethod
    def from_report(cls, report: HealthReport) -> "HealthReportDTO":
        steps = [HealthStepDTO.from_step(step) for step in report.steps]
        return cls(
            device_id=report.device_id,
            host_ip=report.host_ip,
            status=report.status,
            ok=report.ok,
            checked_at=report.checked_at,
            passed_steps=sum(1 for step in steps if step.ok),
            total_steps=len(steps),
            steps=steps,
        )


@dataclass(frozen=True, slots=True)
class ProbeResultDTO:
    """Result of `POST /devices/{id}/probe`: the report plus the stored row."""

    report: HealthReportDTO
    device: DeviceDTO


@dataclass(frozen=True, slots=True)
class HotspotSessionDTO:
    """One row of `/ip/hotspot/active`, normalised for the UI."""

    session_id: str
    username: str
    ip_address: str | None
    mac_address: str | None
    uptime: str | None
    bytes_in: int | None
    bytes_out: int | None
    login_by: str | None
    data_used_in: int = 0
    data_used_out: int = 0
    data_used_bytes: int = 0


@dataclass(frozen=True, slots=True)
class ActiveSessionsDTO:
    device_id: int
    host_ip: str
    fetched_at: datetime
    total: int
    sessions: list[HotspotSessionDTO]


# ------------------------------------------------------ hotspot templates ---
@dataclass(frozen=True, slots=True)
class TemplateCatalogDTO:
    """Local files, optionally annotated with what the router currently has."""

    local: list[str]
    live: list[str] | None
    live_error: str | None


@dataclass(frozen=True, slots=True)
class LocalTemplateDTO:
    filename: str
    #: Raw local file - still contains `{{PORTAL_BASE_URL}}`.
    content: str
    #: The same file with the portal URL injected (what an upload sends).
    rendered: str
    portal_base_url: str
    byte_size: int
    line_count: int
    placeholder_count: int


@dataclass(frozen=True, slots=True)
class LiveTemplateDTO:
    filename: str
    content: str
    byte_size: int
    line_count: int
    transfer_protocol: str


@dataclass(frozen=True, slots=True)
class TemplateUploadDTO:
    filename: str
    bytes_written: int
    portal_base_url: str
    placeholder_count: int
    uploaded_at: datetime


# ------------------------------------------------------- overview / ports ---
@dataclass(frozen=True, slots=True)
class DeviceOverviewDTO:
    device_id: int
    host_ip: str
    api_port: int
    protocol: str
    status: str
    radius_status: str
    last_check: datetime | None
    os_version: str | None
    identity: str | None
    board_name: str | None
    architecture: str | None
    uptime: str | None
    cpu_load: int | None
    cpu_count: int | None
    cpu_frequency: int | None
    free_memory: int | None
    total_memory: int | None
    temperature: int | None
    active_sessions: int
    capacity: int | None
    hotspot_addresses: list[str]
    # RouterOS licence + clock (best-effort: CHR/limited builds omit them).
    license_level: int | None
    clock_date: str | None
    clock_time: str | None
    time_zone: str | None
    fetched_at: datetime


@dataclass(frozen=True, slots=True)
class InterfaceDTO:
    name: str
    type: str
    running: bool
    disabled: bool
    mac_address: str | None
    mtu: int | None
    speed: str | None
    rx_bytes: int | None
    tx_bytes: int | None
    addresses: list[str]


@dataclass(frozen=True, slots=True)
class DeviceInterfacesDTO:
    device_id: int
    host_ip: str
    fetched_at: datetime
    total: int
    interfaces: list[InterfaceDTO]


# ------------------------------------------------------ hotspot & network --
@dataclass(frozen=True, slots=True)
class HotspotServerDTO:
    name: str
    interface: str | None
    profile: str | None
    address_pool: str | None
    idle_timeout: str | None
    status: str


@dataclass(frozen=True, slots=True)
class IpPoolDTO:
    name: str
    ranges: str | None
    comment: str | None


@dataclass(frozen=True, slots=True)
class DhcpLeaseDTO:
    address: str | None
    mac_address: str | None
    host_name: str | None
    server: str | None
    status: str | None
    last_seen: str | None


@dataclass(frozen=True, slots=True)
class WalledGardenDTO:
    """One `/ip/hotspot/walled-garden` row.

    `id` is the RouterOS `.id` (`*1A`); it is required to update or delete the
    entry, so it is part of the API contract.
    """

    id: str | None
    action: str
    server: str | None
    destination: str | None
    port: str | None
    path: str | None
    comment: str | None
    hits: int | None
    origin: str

    @classmethod
    def from_router(cls, row: dict[str, Any]) -> "WalledGardenDTO":
        disabled = _flag(row.get("disabled"))
        dynamic = _flag(row.get("dynamic"))
        # RouterOS stores allow/deny; older rows may still say accept.
        action = str(row.get("action") or "allow").strip().upper()
        if disabled:
            origin = "DISABLED"
        elif dynamic:
            origin = "DYNAMIC"
        else:
            origin = "MANUAL"
        return cls(
            id=_text(row.get(".id")),
            action="ALLOW" if action in {"ACCEPT", "ALLOW"} else "DENY",
            server=_text(row.get("server")) or "all",
            destination=_text(row.get("dst-host")) or _text(row.get("dst-address")),
            port=_text(row.get("dst-port")),
            path=_text(row.get("path")),
            comment=_text(row.get("comment")),
            hits=_int(row.get("hits")),
            origin=origin,
        )


@dataclass(frozen=True, slots=True)
class WalledGardenListDTO:
    device_id: int
    host_ip: str
    fetched_at: datetime
    entries: list[WalledGardenDTO]


# -------------------------------------------------------------- wireless --
@dataclass(frozen=True, slots=True)
class WirelessInterfaceDTO:
    """One wireless interface; `id` is the RouterOS `.id` for the toggle."""

    id: str | None
    name: str
    ssid: str | None
    band: str | None
    frequency: str | None
    channel_width: str | None
    security_profile: str | None
    tx_power: str | None
    mode: str | None
    country: str | None
    mac_address: str | None
    disabled: bool
    status: str


@dataclass(frozen=True, slots=True)
class WirelessListDTO:
    device_id: int
    host_ip: str
    fetched_at: datetime
    interfaces: list[WirelessInterfaceDTO]


# --------------------------------------------------------------- backups --
@dataclass(frozen=True, slots=True)
class BackupFileDTO:
    """A `.backup` file on the router; `id` is the RouterOS `.id`."""

    id: str | None
    name: str
    size: int | None
    created: str | None
    type: str


@dataclass(frozen=True, slots=True)
class BackupListDTO:
    device_id: int
    host_ip: str
    fetched_at: datetime
    files: list[BackupFileDTO]


# ------------------------------------------------------------------ logs --
@dataclass(frozen=True, slots=True)
class LogEntryDTO:
    """One `/log` row. `id` is RouterOS' `.id` or a position fallback."""

    id: str
    time: str | None
    topic: str
    message: str
    severity: str


@dataclass(frozen=True, slots=True)
class LogListDTO:
    device_id: int
    host_ip: str
    fetched_at: datetime
    total: int
    entries: list[LogEntryDTO]


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "yes", "1"}


def _text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True, slots=True)
class HotspotNetworkDTO:
    device_id: int
    host_ip: str
    fetched_at: datetime
    servers: list[HotspotServerDTO]
    pools: list[IpPoolDTO]
    leases: list[DhcpLeaseDTO]
    walled_garden: list[WalledGardenDTO]


# --------------------------------------------- infrastructure topology ----
@dataclass(frozen=True, slots=True)
class InfrastructureDeviceDTO:
    id: int
    public_id: str
    branch_id: int
    branch_name: str | None
    name: str
    device_type: str
    device_type_label: str
    static_ip: str | None
    parent_kind: str
    parent_id: int | None
    parent_key: str | None
    parent_name: str | None
    parent_ip: str | None
    status: str
    latency_ms: int | None
    last_check: datetime | None
    created_at: datetime | None
    updated_at: datetime | None

    @classmethod
    def from_entity(
        cls,
        device: InfrastructureDevice,
        *,
        parent_name: str | None = None,
        parent_ip: str | None = None,
    ) -> "InfrastructureDeviceDTO":
        if device.id is None:
            raise ValueError(
                "Infrastructure device must be persisted before it can be returned."
            )
        return cls(
            id=device.id,
            public_id=device.public_id,
            branch_id=device.branch_id,
            branch_name=device.branch_name,
            name=device.name,
            device_type=device.device_type,
            device_type_label=device.device_type_label,
            static_ip=device.static_ip,
            parent_kind=device.parent_kind,
            parent_id=device.parent_id,
            parent_key=device.parent_key,
            parent_name=parent_name,
            parent_ip=parent_ip,
            status=device.status,
            latency_ms=device.latency_ms,
            last_check=device.last_check,
            created_at=device.created_at,
            updated_at=device.updated_at,
        )


@dataclass(frozen=True, slots=True)
class TopologyNodeDTO:
    key: str
    kind: str
    id: int
    name: str
    device_type: str
    device_type_label: str
    branch_id: int
    branch_name: str | None
    ip: str | None
    status: str
    latency_ms: int | None
    last_check: datetime | None
    parent_key: str | None
    parent_name: str | None
    parent_ip: str | None


@dataclass(frozen=True, slots=True)
class TopologyEdgeDTO:
    source: str
    target: str
    online: bool
    status: str


@dataclass(frozen=True, slots=True)
class TopologyDTO:
    nodes: list[TopologyNodeDTO]
    edges: list[TopologyEdgeDTO]


@dataclass(frozen=True, slots=True)
class ReservedSubnetPoolDTO:
    subnet: str
    gateway: str
    interface: str | None
    server_name: str | None
    reserved_ips: list[str]
    assigned_ips: list[str]
    available_ips: list[str]


@dataclass(frozen=True, slots=True)
class ReservedIpPoolDTO:
    branch_id: int
    branch_name: str | None
    router_id: int | None
    router_configured: bool
    subnet: str | None
    gateway: str | None
    reserved_ips: list[str]
    assigned_ips: list[str]
    available_ips: list[str]
    pools: list[ReservedSubnetPoolDTO]
    message: str | None
