"""Device Management HTTP layer, mounted at `/api/v1/devices`.

    POST   /devices/test-connection   probe unsaved credentials (no DB writes)
    POST   /devices                   create device + FreeRADIUS `nas` row
    GET    /devices                   list with dashboard summary
    GET    /devices/{id}              one device with discovery data
    PUT    /devices/{id}              edit + re-sync the `nas` row
    POST   /devices/{id}/probe        run the 7-step gate
    GET    /devices/{id}/sessions     live hotspot sessions from the router
    POST   /devices/{id}/deactivate   mark INACTIVE (keeps the `nas` row)
    DELETE /devices/{id}              delete device + `nas` row

Every route requires an admin access token. This module is the composition
root for the context: it owns the dependency wiring and nothing else.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.branches.infrastructure.persistence.sqlalchemy.branch_repo import (
    SqlAlchemyBranchRepository,
)
from app.core.config import get_settings
from app.dashboard.application.cache import invalidate_dashboard_health_cache
from app.devices.application.commands.add_device import (
    AddDeviceCommand,
    AddDeviceHandler,
    TestConnectionCommand,
    TestConnectionHandler,
)
from app.devices.application.commands.backups import (
    CreateBackupCommand,
    CreateBackupHandler,
    DeleteBackupCommand,
    DeleteBackupHandler,
    DownloadBackupHandler,
    DownloadBackupQuery,
    ListBackupsHandler,
    ListBackupsQuery,
)
from app.devices.application.commands.deactivate_device import (
    DeactivateDeviceCommand,
    DeactivateDeviceHandler,
    DeleteDeviceCommand,
    DeleteDeviceHandler,
)
from app.devices.application.commands.edit_device import (
    EditDeviceCommand,
    EditDeviceHandler,
)
from app.devices.application.commands.probe_device import (
    ProbeDeviceCommand,
    ProbeDeviceHandler,
)
from app.devices.application.commands.walled_garden import (
    AddWalledGardenRuleCommand,
    AddWalledGardenRuleHandler,
    DeleteWalledGardenRuleCommand,
    DeleteWalledGardenRuleHandler,
    ListWalledGardenHandler,
    ListWalledGardenQuery,
)
from app.devices.application.commands.wireless import (
    ListWirelessHandler,
    ListWirelessQuery,
    SetWirelessEnabledCommand,
    SetWirelessEnabledHandler,
)
from app.devices.application.queries.get_active_sessions import (
    GetActiveSessionsHandler,
    GetActiveSessionsQuery,
)
from app.devices.application.queries.get_device_overview import (
    GetDeviceOverviewHandler,
    GetDeviceOverviewQuery,
)
from app.devices.application.queries.get_hotspot_network import (
    GetHotspotNetworkHandler,
    GetHotspotNetworkQuery,
)
from app.devices.application.queries.get_logs import (
    GetLogsHandler,
    GetLogsQuery,
    MAX_LOG_LIMIT,
)
from app.devices.application.queries.list_interfaces import (
    ListInterfacesHandler,
    ListInterfacesQuery,
)
from app.devices.application.queries.list_devices import (
    GetDeviceByPublicIdHandler,
    GetDeviceByPublicIdQuery,
    GetDeviceHandler,
    GetDeviceQuery,
    ListDevicesHandler,
    ListDevicesQuery,
)
from app.devices.domain.entities.device import PROTOCOL_DEFAULT_PORTS, PROTOCOLS
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.nas_repository import NasRepository
from app.devices.domain.services.device_status_writer import DeviceStatusWriter
from app.devices.domain.services.health_service import HealthService
from app.devices.infrastructure.network.mikrotik_adapter import MikroTikAdapterFactory
from app.devices.infrastructure.network.reachability_factory import (
    ReachabilityAwareFactory,
)
from app.devices.infrastructure.network.file_transfer import FileTransferFactoryImpl
from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
    SqlAlchemyDeviceRepository,
)
from app.devices.infrastructure.persistence.sqlalchemy.nas_repo import (
    SqlAlchemyNasRepository,
)
from app.devices.infrastructure.persistence.sqlalchemy.reachability_repo import (
    SqlAlchemyReachabilityRepository,
)
from app.sessions.domain.repositories.session_repository import SessionRepository
from app.sessions.infrastructure.persistence.sqlalchemy.session_repo import (
    SqlAlchemySessionRepository,
)
from app.shared.persistence.dependencies import get_db

router = APIRouter(prefix="/devices", tags=["devices"])

ProtocolName = Literal["binary", "rest"]


# ------------------------------------------------------------ composition ---
def get_device_repository(
    session: Session = Depends(get_db),
) -> DeviceRepository:
    return SqlAlchemyDeviceRepository(session)


def get_nas_repository(session: Session = Depends(get_db)) -> NasRepository:
    return SqlAlchemyNasRepository(session)


def get_adapter_factory() -> MikroTikAdapterFactory:
    """Adapter factory that records reachability on every live connection.

    Centralised on purpose: any handler that opens a session (overview,
    interfaces, sessions, logs, backups, templates, probe) therefore keeps
    `devices.status` honest, instead of showing a verdict from hours ago.
    """
    return ReachabilityAwareFactory(
        MikroTikAdapterFactory.from_settings(get_settings()),
        DeviceStatusWriter(
            reachability=SqlAlchemyReachabilityRepository(),
            on_change=lambda _device_id: invalidate_dashboard_health_cache(),
        ),
    )


def get_health_service(
    nas_repository: NasRepository = Depends(get_nas_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> HealthService:
    settings = get_settings()
    return HealthService(
        nas_repository=nas_repository,
        adapter_factory=adapter_factory,
        tcp_timeout_seconds=settings.device_tcp_timeout_seconds,
        ping_target=settings.device_ping_target,
        ping_count=settings.device_ping_count,
    )


def get_default_nas_secret() -> str:
    """Fallback secret: the shared RADIUS secret from the environment."""
    return get_settings().radius_shared_secret


def get_branch_name_resolver(
    session: Session = Depends(get_db),
) -> Callable[[int], str | None]:
    """Resolve a branch name for `nas.shortname` / `nas.description`.

    Cross-context read through the Branches repository port; the Devices
    application layer only ever receives a callable.
    """
    repository = SqlAlchemyBranchRepository(session)

    def resolve(branch_id: int) -> str | None:
        branch = repository.get(branch_id)
        return branch.name if branch is not None else None

    return resolve


def get_add_device_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    nas_repository: NasRepository = Depends(get_nas_repository),
    health_service: HealthService = Depends(get_health_service),
    default_nas_secret: str = Depends(get_default_nas_secret),
) -> AddDeviceHandler:
    return AddDeviceHandler(
        device_repository=device_repository,
        nas_repository=nas_repository,
        health_service=health_service,
        default_nas_secret=default_nas_secret,
    )


def get_test_connection_handler(
    health_service: HealthService = Depends(get_health_service),
    default_nas_secret: str = Depends(get_default_nas_secret),
) -> TestConnectionHandler:
    return TestConnectionHandler(
        health_service=health_service, default_nas_secret=default_nas_secret
    )


def get_edit_device_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    nas_repository: NasRepository = Depends(get_nas_repository),
    health_service: HealthService = Depends(get_health_service),
    default_nas_secret: str = Depends(get_default_nas_secret),
) -> EditDeviceHandler:
    return EditDeviceHandler(
        device_repository=device_repository,
        nas_repository=nas_repository,
        health_service=health_service,
        default_nas_secret=default_nas_secret,
    )


def get_probe_device_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    nas_repository: NasRepository = Depends(get_nas_repository),
    health_service: HealthService = Depends(get_health_service),
) -> ProbeDeviceHandler:
    return ProbeDeviceHandler(
        device_repository=device_repository,
        nas_repository=nas_repository,
        health_service=health_service,
    )


def get_deactivate_device_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
) -> DeactivateDeviceHandler:
    return DeactivateDeviceHandler(device_repository=device_repository)


def get_delete_device_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    nas_repository: NasRepository = Depends(get_nas_repository),
) -> DeleteDeviceHandler:
    return DeleteDeviceHandler(
        device_repository=device_repository, nas_repository=nas_repository
    )


def get_list_devices_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
) -> ListDevicesHandler:
    return ListDevicesHandler(device_repository)


def get_get_device_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
) -> GetDeviceHandler:
    return GetDeviceHandler(device_repository)


def get_get_device_by_public_id_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
) -> GetDeviceByPublicIdHandler:
    return GetDeviceByPublicIdHandler(device_repository)


def get_session_repository(
    session: Session = Depends(get_db),
) -> SessionRepository:
    return SqlAlchemySessionRepository(session)


def get_active_sessions_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
    session_repository: SessionRepository = Depends(get_session_repository),
) -> GetActiveSessionsHandler:
    return GetActiveSessionsHandler(
        device_repository=device_repository,
        adapter_factory=adapter_factory,
        sessions=session_repository,
    )


def get_overview_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> GetDeviceOverviewHandler:
    return GetDeviceOverviewHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


def get_interfaces_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> ListInterfacesHandler:
    return ListInterfacesHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


def get_hotspot_network_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> GetHotspotNetworkHandler:
    return GetHotspotNetworkHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


def get_list_walled_garden_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> ListWalledGardenHandler:
    return ListWalledGardenHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


def get_add_walled_garden_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> AddWalledGardenRuleHandler:
    return AddWalledGardenRuleHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


def get_delete_walled_garden_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> DeleteWalledGardenRuleHandler:
    return DeleteWalledGardenRuleHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


def get_list_wireless_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> ListWirelessHandler:
    return ListWirelessHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


def get_set_wireless_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> SetWirelessEnabledHandler:
    return SetWirelessEnabledHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


def get_file_transfer_factory() -> FileTransferFactoryImpl:
    return FileTransferFactoryImpl.from_settings(get_settings())


def get_list_backups_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> ListBackupsHandler:
    return ListBackupsHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


def get_create_backup_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> CreateBackupHandler:
    return CreateBackupHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


def get_delete_backup_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> DeleteBackupHandler:
    return DeleteBackupHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


def get_download_backup_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
    transfer_factory: FileTransferFactoryImpl = Depends(get_file_transfer_factory),
) -> DownloadBackupHandler:
    return DownloadBackupHandler(
        device_repository=device_repository,
        adapter_factory=adapter_factory,
        transfer_factory=transfer_factory,
    )


def get_logs_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> GetLogsHandler:
    return GetLogsHandler(
        device_repository=device_repository, adapter_factory=adapter_factory
    )


# ------------------------------------------------------------- contracts ---
class TestConnectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    host_ip: str = Field(min_length=1, max_length=45)
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    protocol: ProtocolName = "binary"
    api_port: int | None = Field(default=None, ge=1, le=65535)
    nas_secret: str | None = Field(default=None, max_length=60)
    branch_id: int | None = Field(default=None, ge=1)
    branch_name: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def _default_port(self) -> "TestConnectionRequest":
        if self.api_port is None:
            self.api_port = PROTOCOL_DEFAULT_PORTS[self.protocol]
        return self


class CreateDeviceRequest(TestConnectionRequest):
    branch_id: int = Field(ge=1)
    capacity: int | None = Field(default=None, ge=0)
    probe: bool = True


class UpdateDeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    branch_id: int | None = Field(default=None, ge=1)
    host_ip: str | None = Field(default=None, min_length=1, max_length=45)
    username: str | None = Field(default=None, min_length=1, max_length=64)
    password: str | None = Field(default=None, min_length=1, max_length=128)
    protocol: ProtocolName | None = None
    api_port: int | None = Field(default=None, ge=1, le=65535)
    capacity: int | None = Field(default=None, ge=0)
    nas_secret: str | None = Field(default=None, max_length=60)
    branch_name: str | None = Field(default=None, max_length=128)
    probe: bool = False

    @model_validator(mode="after")
    def _at_least_one_field(self) -> "UpdateDeviceRequest":
        editable = self.model_fields_set - {"probe"}
        if not editable:
            raise ValueError("Provide at least one field to update.")
        return self


class DeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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
    nas_secret: str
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


class DeviceSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total: int
    active: int
    unreachable: int
    inactive: int


class DeviceListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[DeviceResponse]
    total: int
    page: int
    page_size: int
    summary: DeviceSummaryResponse


class HealthStepResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    step: int
    name: str
    ok: bool
    detail: str
    data: dict[str, Any]


class HealthReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int | None
    host_ip: str
    status: str
    ok: bool
    checked_at: datetime
    passed_steps: int
    total_steps: int
    steps: list[HealthStepResponse]


class ProbeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    report: HealthReportResponse
    device: DeviceResponse


class HotspotSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_id: str
    username: str
    ip_address: str | None
    mac_address: str | None
    uptime: str | None
    bytes_in: int | None
    bytes_out: int | None
    login_by: str | None
    data_used_in: int | None = None
    data_used_out: int | None = None
    data_used_bytes: int | None = None


class ActiveSessionsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int
    host_ip: str
    fetched_at: datetime
    total: int
    sessions: list[HotspotSessionResponse]


class DeviceOverviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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
    license_level: int | None
    clock_date: str | None
    clock_time: str | None
    time_zone: str | None
    fetched_at: datetime


class InterfaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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


class DeviceInterfacesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int
    host_ip: str
    fetched_at: datetime
    total: int
    interfaces: list[InterfaceResponse]


class HotspotServerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    interface: str | None
    profile: str | None
    address_pool: str | None
    idle_timeout: str | None
    status: str


class IpPoolResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    ranges: str | None
    comment: str | None


class DhcpLeaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    address: str | None
    mac_address: str | None
    host_name: str | None
    server: str | None
    status: str | None
    last_seen: str | None


class WalledGardenResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str | None
    action: str
    server: str | None
    destination: str | None
    port: str | None
    path: str | None
    comment: str | None
    hits: int | None
    origin: str


class WalledGardenListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int
    host_ip: str
    fetched_at: datetime
    entries: list[WalledGardenResponse]


class WalledGardenRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    dst_host: str | None = Field(default=None, max_length=255)
    dst_address: str | None = Field(default=None, max_length=64)
    dst_port: str | None = Field(default=None, max_length=32)
    path: str | None = Field(default=None, max_length=255)
    action: Literal["allow", "deny"] = "allow"
    comment: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _needs_destination(self) -> "WalledGardenRuleRequest":
        if not (self.dst_host or self.dst_address):
            raise ValueError("Provide dst_host or dst_address.")
        return self


class WirelessInterfaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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


class WirelessListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int
    host_ip: str
    fetched_at: datetime
    interfaces: list[WirelessInterfaceResponse]


class WirelessToggleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class BackupFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str | None
    name: str
    size: int | None
    created: str | None
    type: str


class BackupListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int
    host_ip: str
    fetched_at: datetime
    files: list[BackupFileResponse]


class CreateBackupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, max_length=64)


class LogEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    time: str | None
    topic: str
    message: str
    severity: str


class LogListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int
    host_ip: str
    fetched_at: datetime
    total: int
    entries: list[LogEntryResponse]


class HotspotNetworkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int
    host_ip: str
    fetched_at: datetime
    servers: list[HotspotServerResponse]
    pools: list[IpPoolResponse]
    leases: list[DhcpLeaseResponse]
    walled_garden: list[WalledGardenResponse]


# --------------------------------------------------------------- routes ---
@router.post(
    "/test-connection",
    response_model=HealthReportResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Probe unsaved credentials with the 7-step gate",
)
def test_connection(
    payload: TestConnectionRequest,
    handler: TestConnectionHandler = Depends(get_test_connection_handler),
) -> HealthReportResponse:
    report = handler.handle(TestConnectionCommand(**payload.model_dump()))
    return HealthReportResponse.model_validate(report)


@router.post(
    "",
    response_model=DeviceResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_admin)],
    summary="Register a device and its FreeRADIUS NAS entry",
)
def create_device(
    payload: CreateDeviceRequest,
    handler: AddDeviceHandler = Depends(get_add_device_handler),
    resolve_branch_name: Callable[[int], str | None] = Depends(
        get_branch_name_resolver
    ),
) -> DeviceResponse:
    command = AddDeviceCommand(
        **payload.model_dump(exclude={"branch_name"}),
        branch_name=payload.branch_name or resolve_branch_name(payload.branch_id),
    )
    return DeviceResponse.model_validate(handler.handle(command))


@router.get(
    "",
    response_model=DeviceListResponse,
    dependencies=[Depends(get_current_admin)],
    summary="List devices with dashboard summary",
)
def list_devices(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    branch_id: int | None = Query(default=None, ge=1),
    device_status: str | None = Query(
        default=None, alias="status", description="ACTIVE | INACTIVE | UNREACHABLE"
    ),
    search: str | None = Query(default=None, max_length=128),
    handler: ListDevicesHandler = Depends(get_list_devices_handler),
) -> DeviceListResponse:
    result = handler.handle(
        ListDevicesQuery(
            page=page,
            page_size=page_size,
            branch_id=branch_id,
            status=device_status,
            search=search,
        )
    )
    return DeviceListResponse.model_validate(result)


@router.get(
    "/by-public-id/{public_id}",
    response_model=DeviceResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Fetch one device by its URL-safe public id",
)
def get_device_by_public_id(
    public_id: str,
    handler: GetDeviceByPublicIdHandler = Depends(
        get_get_device_by_public_id_handler
    ),
) -> DeviceResponse:
    return DeviceResponse.model_validate(
        handler.handle(GetDeviceByPublicIdQuery(public_id=public_id))
    )


@router.get(
    "/{device_id}",
    response_model=DeviceResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Fetch one device with its discovery data",
)
def get_device(
    device_id: int,
    handler: GetDeviceHandler = Depends(get_get_device_handler),
) -> DeviceResponse:
    return DeviceResponse.model_validate(
        handler.handle(GetDeviceQuery(device_id=device_id))
    )


@router.put(
    "/{device_id}",
    response_model=DeviceResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Edit a device and re-sync its NAS entry",
)
def update_device(
    device_id: int,
    payload: UpdateDeviceRequest,
    handler: EditDeviceHandler = Depends(get_edit_device_handler),
    resolve_branch_name: Callable[[int], str | None] = Depends(
        get_branch_name_resolver
    ),
) -> DeviceResponse:
    data = payload.model_dump(exclude_unset=True)
    probe = bool(data.pop("probe", False))
    branch_name = data.pop("branch_name", None)
    branch_id = data.get("branch_id")
    if branch_name is None and branch_id is not None:
        branch_name = resolve_branch_name(branch_id)

    command = EditDeviceCommand(
        device_id=device_id, probe=probe, **data, branch_name=branch_name
    )
    return DeviceResponse.model_validate(handler.handle(command))


@router.post(
    "/{device_id}/probe",
    response_model=ProbeResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Run the full 7-step health check and auto-discovery",
)
def probe_device(
    device_id: int,
    handler: ProbeDeviceHandler = Depends(get_probe_device_handler),
) -> ProbeResponse:
    result = handler.handle(ProbeDeviceCommand(device_id=device_id))
    return ProbeResponse.model_validate(result)


@router.get(
    "/{device_id}/sessions",
    response_model=ActiveSessionsResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Active hotspot sessions read from the router",
)
def active_sessions(
    device_id: int,
    handler: GetActiveSessionsHandler = Depends(get_active_sessions_handler),
) -> ActiveSessionsResponse:
    result = handler.handle(GetActiveSessionsQuery(device_id=device_id))
    return ActiveSessionsResponse.model_validate(result)


@router.get(
    "/{device_id}/overview",
    response_model=DeviceOverviewResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Live router health for the device header and overview grid",
)
def device_overview(
    device_id: int,
    handler: GetDeviceOverviewHandler = Depends(get_overview_handler),
) -> DeviceOverviewResponse:
    return DeviceOverviewResponse.model_validate(
        handler.handle(GetDeviceOverviewQuery(device_id=device_id))
    )


@router.get(
    "/{device_id}/interfaces",
    response_model=DeviceInterfacesResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Interfaces with addresses and counters",
)
def device_interfaces(
    device_id: int,
    handler: ListInterfacesHandler = Depends(get_interfaces_handler),
) -> DeviceInterfacesResponse:
    return DeviceInterfacesResponse.model_validate(
        handler.handle(ListInterfacesQuery(device_id=device_id))
    )


@router.get(
    "/{device_id}/hotspot-network",
    response_model=HotspotNetworkResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Hotspot servers, IP pools, DHCP leases and walled garden",
)
def device_hotspot_network(
    device_id: int,
    handler: GetHotspotNetworkHandler = Depends(get_hotspot_network_handler),
) -> HotspotNetworkResponse:
    return HotspotNetworkResponse.model_validate(
        handler.handle(GetHotspotNetworkQuery(device_id=device_id))
    )


@router.get(
    "/{device_id}/walled-garden",
    response_model=WalledGardenListResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Walled garden rules on the router",
)
def list_walled_garden(
    device_id: int,
    handler: ListWalledGardenHandler = Depends(get_list_walled_garden_handler),
) -> WalledGardenListResponse:
    return WalledGardenListResponse.model_validate(
        handler.handle(ListWalledGardenQuery(device_id=device_id))
    )


@router.post(
    "/{device_id}/walled-garden",
    response_model=WalledGardenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_admin)],
    summary="Add a walled garden rule on the router",
)
def add_walled_garden_rule(
    device_id: int,
    payload: WalledGardenRuleRequest,
    handler: AddWalledGardenRuleHandler = Depends(get_add_walled_garden_handler),
) -> WalledGardenResponse:
    created = handler.handle(
        AddWalledGardenRuleCommand(device_id=device_id, **payload.model_dump())
    )
    return WalledGardenResponse.model_validate(created)


@router.delete(
    "/{device_id}/walled-garden/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(get_current_admin)],
    summary="Delete a walled garden rule from the router",
)
def delete_walled_garden_rule(
    device_id: int,
    rule_id: str,
    handler: DeleteWalledGardenRuleHandler = Depends(
        get_delete_walled_garden_handler
    ),
) -> Response:
    handler.handle(
        DeleteWalledGardenRuleCommand(device_id=device_id, rule_id=rule_id)
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{device_id}/wireless",
    response_model=WirelessListResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Wireless interfaces on the router",
)
def list_wireless(
    device_id: int,
    handler: ListWirelessHandler = Depends(get_list_wireless_handler),
) -> WirelessListResponse:
    return WirelessListResponse.model_validate(
        handler.handle(ListWirelessQuery(device_id=device_id))
    )


@router.post(
    "/{device_id}/wireless/{interface_id}/toggle",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(get_current_admin)],
    summary="Enable or disable a wireless interface",
)
def toggle_wireless(
    device_id: int,
    interface_id: str,
    payload: WirelessToggleRequest,
    handler: SetWirelessEnabledHandler = Depends(get_set_wireless_handler),
) -> Response:
    handler.handle(
        SetWirelessEnabledCommand(
            device_id=device_id,
            interface_id=interface_id,
            enabled=payload.enabled,
        )
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{device_id}/backups",
    response_model=BackupListResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Backup files stored on the router",
)
def list_backups(
    device_id: int,
    handler: ListBackupsHandler = Depends(get_list_backups_handler),
) -> BackupListResponse:
    return BackupListResponse.model_validate(
        handler.handle(ListBackupsQuery(device_id=device_id))
    )


@router.post(
    "/{device_id}/backups",
    response_model=BackupListResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_admin)],
    summary="Create a binary backup on the router and return the new list",
)
def create_backup(
    device_id: int,
    payload: CreateBackupRequest,
    handler: CreateBackupHandler = Depends(get_create_backup_handler),
) -> BackupListResponse:
    return BackupListResponse.model_validate(
        handler.handle(
            CreateBackupCommand(device_id=device_id, name=payload.name)
        )
    )


@router.get(
    "/{device_id}/backups/{filename}/download",
    dependencies=[Depends(get_current_admin)],
    summary="Download a backup file from the router over FTP/SFTP",
)
def download_backup(
    device_id: int,
    filename: str,
    handler: DownloadBackupHandler = Depends(get_download_backup_handler),
) -> Response:
    download = handler.handle(
        DownloadBackupQuery(device_id=device_id, filename=filename)
    )
    return Response(
        content=download.content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{quote(download.filename)}"'
            )
        },
    )


@router.delete(
    "/{device_id}/backups/{file_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(get_current_admin)],
    summary="Delete a backup file from the router",
)
def delete_backup(
    device_id: int,
    file_id: str,
    handler: DeleteBackupHandler = Depends(get_delete_backup_handler),
) -> Response:
    handler.handle(DeleteBackupCommand(device_id=device_id, file_id=file_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{device_id}/logs",
    response_model=LogListResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Router log buffer (newest first)",
)
def device_logs(
    device_id: int,
    limit: int = Query(default=200, ge=1, le=MAX_LOG_LIMIT),
    handler: GetLogsHandler = Depends(get_logs_handler),
) -> LogListResponse:
    return LogListResponse.model_validate(
        handler.handle(GetLogsQuery(device_id=device_id, limit=limit))
    )


@router.post(
    "/{device_id}/deactivate",
    response_model=DeviceResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Disable a device (the NAS entry is kept)",
)
def deactivate_device(
    device_id: int,
    handler: DeactivateDeviceHandler = Depends(get_deactivate_device_handler),
) -> DeviceResponse:
    return DeviceResponse.model_validate(
        handler.handle(DeactivateDeviceCommand(device_id=device_id))
    )


@router.delete(
    "/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(get_current_admin)],
    summary="Delete a device and its FreeRADIUS NAS entry",
)
def delete_device(
    device_id: int,
    handler: DeleteDeviceHandler = Depends(get_delete_device_handler),
) -> Response:
    handler.handle(DeleteDeviceCommand(device_id=device_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# `PROTOCOLS` is re-exported for the OpenAPI enum in future schema versions.
__all__ = ["router", "PROTOCOLS"]
