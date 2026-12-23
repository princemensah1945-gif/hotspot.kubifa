"""Infrastructure Topology & Device Manager HTTP layer, under `/api/v1/devices`.

    GET  /devices/topology             routers + downstream hardware graph
    GET  /devices/reserved-ips         available IPs from the 20-IP pool
    POST /devices/infrastructure       register a switch / AP / PtP / router

Included BEFORE `device_router` so the static paths win over `/{device_id}`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.branches.infrastructure.persistence.sqlalchemy.branch_repo import (
    SqlAlchemyBranchRepository,
)
from app.core.config import get_settings
from app.devices.application.commands.add_infrastructure_device import (
    AddInfrastructureDeviceCommand,
    AddInfrastructureDeviceHandler,
)
from app.devices.application.commands.update_infrastructure_device import (
    DeleteInfrastructureDeviceCommand,
    DeleteInfrastructureDeviceHandler,
    UpdateInfrastructureDeviceCommand,
    UpdateInfrastructureDeviceHandler,
)
from app.devices.application.queries.infrastructure_topology import (
    GetTopologyHandler,
    GetTopologyQuery,
)
from app.devices.application.queries.reserved_ips import (
    ReservedIpPoolHandler,
    ReservedIpPoolQuery,
)
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.infrastructure_device_repository import (
    InfrastructureDeviceRepository,
)
from app.devices.infrastructure.network.mikrotik_adapter import MikroTikAdapterFactory
from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
    SqlAlchemyDeviceRepository,
)
from app.devices.infrastructure.persistence.sqlalchemy.infrastructure_repo import (
    SqlAlchemyInfrastructureDeviceRepository,
)
from app.shared.persistence.dependencies import get_db

router = APIRouter(prefix="/devices", tags=["devices"])

DeviceTypeName = Literal[
    "mikrotik_hap_ax3",
    "cudy_ax3000_outdoor_ap",
    "cudy_8port_managed_switch",
    "unmanaged_switch",
    "point_to_point",
]
ParentKindName = Literal["router", "infrastructure"]


# ------------------------------------------------------------ composition ---
def get_device_repository(
    session: Session = Depends(get_db),
) -> DeviceRepository:
    return SqlAlchemyDeviceRepository(session)


def get_branch_repository(
    session: Session = Depends(get_db),
) -> SqlAlchemyBranchRepository:
    return SqlAlchemyBranchRepository(session)


def get_infrastructure_repository(
    session: Session = Depends(get_db),
) -> InfrastructureDeviceRepository:
    return SqlAlchemyInfrastructureDeviceRepository(session)


def get_adapter_factory() -> MikroTikAdapterFactory:
    return MikroTikAdapterFactory.from_settings(get_settings())


def get_topology_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    infrastructure_repository: InfrastructureDeviceRepository = Depends(
        get_infrastructure_repository
    ),
) -> GetTopologyHandler:
    return GetTopologyHandler(
        device_repository=device_repository,
        infrastructure_repository=infrastructure_repository,
    )


def get_reserved_ip_handler(
    branch_repository: SqlAlchemyBranchRepository = Depends(get_branch_repository),
    device_repository: DeviceRepository = Depends(get_device_repository),
    infrastructure_repository: InfrastructureDeviceRepository = Depends(
        get_infrastructure_repository
    ),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> ReservedIpPoolHandler:
    return ReservedIpPoolHandler(
        branch_repository=branch_repository,
        device_repository=device_repository,
        infrastructure_repository=infrastructure_repository,
        adapter_factory=adapter_factory,
    )


def get_add_infrastructure_handler(
    branch_repository: SqlAlchemyBranchRepository = Depends(get_branch_repository),
    device_repository: DeviceRepository = Depends(get_device_repository),
    infrastructure_repository: InfrastructureDeviceRepository = Depends(
        get_infrastructure_repository
    ),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> AddInfrastructureDeviceHandler:
    return AddInfrastructureDeviceHandler(
        branch_repository=branch_repository,
        device_repository=device_repository,
        infrastructure_repository=infrastructure_repository,
        adapter_factory=adapter_factory,
    )


def get_update_infrastructure_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    infrastructure_repository: InfrastructureDeviceRepository = Depends(
        get_infrastructure_repository
    ),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> UpdateInfrastructureDeviceHandler:
    return UpdateInfrastructureDeviceHandler(
        device_repository=device_repository,
        infrastructure_repository=infrastructure_repository,
        adapter_factory=adapter_factory,
    )


def get_delete_infrastructure_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    infrastructure_repository: InfrastructureDeviceRepository = Depends(
        get_infrastructure_repository
    ),
    adapter_factory: MikroTikAdapterFactory = Depends(get_adapter_factory),
) -> DeleteInfrastructureDeviceHandler:
    return DeleteInfrastructureDeviceHandler(
        device_repository=device_repository,
        infrastructure_repository=infrastructure_repository,
        adapter_factory=adapter_factory,
    )


# ---------------------------------------------------------------- schemas ---
class TopologyNodeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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


class TopologyEdgeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    target: str
    online: bool
    status: str


class TopologyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    nodes: list[TopologyNodeResponse]
    edges: list[TopologyEdgeResponse]


class ReservedSubnetPoolResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    subnet: str
    gateway: str
    interface: str | None
    server_name: str | None
    reserved_ips: list[str]
    assigned_ips: list[str]
    available_ips: list[str]


class ReservedIpPoolResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    branch_id: int
    branch_name: str | None
    router_id: int | None
    router_configured: bool
    subnet: str | None
    gateway: str | None
    reserved_ips: list[str]
    assigned_ips: list[str]
    available_ips: list[str]
    pools: list[ReservedSubnetPoolResponse]
    message: str | None


class AddInfrastructureDeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=128)
    branch_id: int = Field(ge=1)
    parent_kind: ParentKindName
    parent_id: int = Field(ge=1)
    device_type: DeviceTypeName
    static_ip: str | None = Field(default=None, max_length=45)
    adopt_existing: bool = False


class UpdateInfrastructureDeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=128)
    device_type: DeviceTypeName
    parent_kind: ParentKindName
    parent_id: int = Field(ge=1)
    static_ip: str | None = Field(default=None, max_length=45)
    adopt_existing: bool = False


class InfrastructureDeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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


# ---------------------------------------------------------------- routes ---
@router.get(
    "/topology",
    response_model=TopologyResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Infrastructure topology graph (routers and downstream hardware)",
)
def get_topology(
    branch_id: int | None = Query(default=None, ge=1),
    handler: GetTopologyHandler = Depends(get_topology_handler),
) -> TopologyResponse:
    return TopologyResponse.model_validate(
        handler.handle(GetTopologyQuery(branch_id=branch_id))
    )


@router.get(
    "/reserved-ips",
    response_model=ReservedIpPoolResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Available static IPs from the branch's 20-IP reserved pool",
)
def get_reserved_ips(
    branch_id: int = Query(ge=1),
    router_id: int | None = Query(default=None, ge=1),
    handler: ReservedIpPoolHandler = Depends(get_reserved_ip_handler),
) -> ReservedIpPoolResponse:
    return ReservedIpPoolResponse.model_validate(
        handler.handle(
            ReservedIpPoolQuery(branch_id=branch_id, router_id=router_id)
        )
    )


@router.post(
    "/infrastructure",
    response_model=InfrastructureDeviceResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_admin)],
    summary="Register downstream infrastructure hardware",
)
def add_infrastructure_device(
    payload: AddInfrastructureDeviceRequest,
    handler: AddInfrastructureDeviceHandler = Depends(
        get_add_infrastructure_handler
    ),
) -> InfrastructureDeviceResponse:
    result = handler.handle(
        AddInfrastructureDeviceCommand(
            name=payload.name,
            branch_id=payload.branch_id,
            device_type=payload.device_type,
            parent_kind=payload.parent_kind,
            parent_id=payload.parent_id,
            static_ip=payload.static_ip,
            adopt_existing=payload.adopt_existing,
        )
    )
    return InfrastructureDeviceResponse.model_validate(result)


@router.put(
    "/infrastructure/{device_id}",
    response_model=InfrastructureDeviceResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Edit downstream infrastructure hardware",
)
def update_infrastructure_device(
    device_id: int,
    payload: UpdateInfrastructureDeviceRequest,
    handler: UpdateInfrastructureDeviceHandler = Depends(
        get_update_infrastructure_handler
    ),
) -> InfrastructureDeviceResponse:
    result = handler.handle(
        UpdateInfrastructureDeviceCommand(
            device_id=device_id,
            name=payload.name,
            device_type=payload.device_type,
            parent_kind=payload.parent_kind,
            parent_id=payload.parent_id,
            static_ip=payload.static_ip,
            adopt_existing=payload.adopt_existing,
        )
    )
    return InfrastructureDeviceResponse.model_validate(result)


@router.delete(
    "/infrastructure/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(get_current_admin)],
    summary="Delete downstream infrastructure hardware",
)
def delete_infrastructure_device(
    device_id: int,
    handler: DeleteInfrastructureDeviceHandler = Depends(
        get_delete_infrastructure_handler
    ),
) -> Response:
    handler.handle(DeleteInfrastructureDeviceCommand(device_id=device_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
