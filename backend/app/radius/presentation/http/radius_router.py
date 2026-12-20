"""RADIUS configuration HTTP layer, mounted at `/api/v1/radius`.

    GET    /radius                    list configurations (status badge data)
    GET    /radius/{id}               one configuration
    POST   /radius                    create a custom configuration
    PUT    /radius/{id}               edit a configuration
    DELETE /radius/{id}               delete a custom config (403 for default)
    POST   /radius/{id}/apply         push to ACTIVE devices via REST /radius/add
    POST   /radius/{id}/check         probe now (Status-Server)
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.core.config import get_settings
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.nas_repository import NasRepository
from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
    SqlAlchemyDeviceRepository,
)
from app.devices.infrastructure.persistence.sqlalchemy.nas_repo import (
    SqlAlchemyNasRepository,
)
from app.radius.application.commands.apply_radius_to_device import (
    ApplyRadiusToDeviceCommand,
    ApplyRadiusToDeviceHandler,
)
from app.radius.application.commands.check_radius_health import (
    CheckRadiusHealthHandler,
)
from app.radius.application.commands.create_radius import (
    CreateRadiusCommand,
    CreateRadiusHandler,
)
from app.radius.application.commands.delete_radius import (
    DeleteRadiusCommand,
    DeleteRadiusHandler,
)
from app.radius.application.commands.update_radius import (
    UpdateRadiusCommand,
    UpdateRadiusHandler,
)
from app.radius.application.dto import RadiusApplyResultDTO, RadiusConfigDTO
from app.radius.application.queries.list_radius import (
    GetRadiusHandler,
    GetRadiusQuery,
    ListRadiusHandler,
)
from app.radius.domain.repositories.radius_repository import RadiusRepository
from app.radius.infrastructure.network.radius_applier import RadiusApplierFactory
from app.radius.infrastructure.network.radius_pinger import RadiusPinger
from app.radius.infrastructure.persistence.sqlalchemy.radius_repo import (
    SqlAlchemyRadiusRepository,
)
from app.shared.persistence.dependencies import get_db

router = APIRouter(prefix="/radius", tags=["radius"])


# ------------------------------------------------------------ composition ---
def get_radius_repository(session: Session = Depends(get_db)) -> RadiusRepository:
    return SqlAlchemyRadiusRepository(session)


def get_device_repository(session: Session = Depends(get_db)) -> DeviceRepository:
    return SqlAlchemyDeviceRepository(session)


def get_nas_repository(session: Session = Depends(get_db)) -> NasRepository:
    return SqlAlchemyNasRepository(session)


def get_pinger() -> RadiusPinger:
    return RadiusPinger(timeout=get_settings().radius_status_timeout_seconds)


def get_list_handler(
    repository: RadiusRepository = Depends(get_radius_repository),
) -> ListRadiusHandler:
    return ListRadiusHandler(repository=repository)


def get_detail_handler(
    repository: RadiusRepository = Depends(get_radius_repository),
) -> GetRadiusHandler:
    return GetRadiusHandler(repository=repository)


def get_create_handler(
    repository: RadiusRepository = Depends(get_radius_repository),
) -> CreateRadiusHandler:
    return CreateRadiusHandler(repository=repository)


def get_update_handler(
    repository: RadiusRepository = Depends(get_radius_repository),
) -> UpdateRadiusHandler:
    return UpdateRadiusHandler(repository=repository)


def get_delete_handler(
    repository: RadiusRepository = Depends(get_radius_repository),
) -> DeleteRadiusHandler:
    return DeleteRadiusHandler(repository=repository)


def get_apply_handler(
    repository: RadiusRepository = Depends(get_radius_repository),
    devices: DeviceRepository = Depends(get_device_repository),
    nas_repository: NasRepository = Depends(get_nas_repository),
) -> ApplyRadiusToDeviceHandler:
    return ApplyRadiusToDeviceHandler(
        repository=repository,
        device_repository=devices,
        nas_repository=nas_repository,
        applier_factory=RadiusApplierFactory.from_settings(get_settings()),
    )


def get_check_handler(
    repository: RadiusRepository = Depends(get_radius_repository),
    pinger: RadiusPinger = Depends(get_pinger),
) -> CheckRadiusHealthHandler:
    return CheckRadiusHealthHandler(repository=repository, pinger=pinger)


# -------------------------------------------------------------- contracts ---
class RadiusConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    server_ip: str
    secret: str
    auth_port: int
    acct_port: int
    is_default: bool
    status: str
    has_secret: bool
    last_checked: datetime | None
    created_at: datetime | None
    updated_at: datetime | None


class CreateRadiusRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    server_ip: str = Field(min_length=1, max_length=253)
    secret: str = Field(default="", max_length=128)
    auth_port: int = Field(default=1812, ge=1, le=65535)
    acct_port: int = Field(default=1813, ge=1, le=65535)


class UpdateRadiusRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    server_ip: str | None = Field(default=None, min_length=1, max_length=253)
    secret: str | None = Field(default=None, max_length=128)
    auth_port: int | None = Field(default=None, ge=1, le=65535)
    acct_port: int | None = Field(default=None, ge=1, le=65535)


class ApplyRadiusRequest(BaseModel):
    device_ids: list[int] = Field(min_length=1)


class ApplyRadiusTargetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int
    host_ip: str
    ok: bool
    error: str | None


class ApplyRadiusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    config_id: int
    name: str
    server_ip: str
    applied: int
    results: list[ApplyRadiusTargetResponse]


def _config_response(dto: RadiusConfigDTO) -> RadiusConfigResponse:
    return RadiusConfigResponse.model_validate(dto)


def _apply_response(dto: RadiusApplyResultDTO) -> ApplyRadiusResponse:
    return ApplyRadiusResponse(
        config_id=dto.config_id,
        name=dto.name,
        server_ip=dto.server_ip,
        applied=dto.applied,
        results=[
            ApplyRadiusTargetResponse.model_validate(item) for item in dto.results
        ],
    )


# ----------------------------------------------------------------- routes ---
@router.get(
    "",
    response_model=list[RadiusConfigResponse],
    dependencies=[Depends(get_current_admin)],
    summary="List RADIUS configurations",
)
def list_radius(
    handler: ListRadiusHandler = Depends(get_list_handler),
) -> list[RadiusConfigResponse]:
    return [_config_response(dto) for dto in handler.handle()]


@router.get(
    "/{config_id}",
    response_model=RadiusConfigResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Read one RADIUS configuration",
)
def get_radius(
    config_id: int,
    handler: GetRadiusHandler = Depends(get_detail_handler),
) -> RadiusConfigResponse:
    return _config_response(handler.handle(GetRadiusQuery(config_id=config_id)))


@router.post(
    "",
    response_model=RadiusConfigResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_admin)],
    summary="Create a custom RADIUS configuration",
)
def create_radius(
    payload: CreateRadiusRequest,
    handler: CreateRadiusHandler = Depends(get_create_handler),
) -> RadiusConfigResponse:
    return _config_response(
        handler.handle(
            CreateRadiusCommand(
                name=payload.name,
                server_ip=payload.server_ip,
                secret=payload.secret,
                auth_port=payload.auth_port,
                acct_port=payload.acct_port,
            )
        )
    )


@router.put(
    "/{config_id}",
    response_model=RadiusConfigResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Edit a RADIUS configuration",
)
def update_radius(
    config_id: int,
    payload: UpdateRadiusRequest,
    handler: UpdateRadiusHandler = Depends(get_update_handler),
) -> RadiusConfigResponse:
    return _config_response(
        handler.handle(
            UpdateRadiusCommand(
                config_id=config_id,
                name=payload.name,
                server_ip=payload.server_ip,
                secret=payload.secret,
                auth_port=payload.auth_port,
                acct_port=payload.acct_port,
            )
        )
    )


@router.delete(
    "/{config_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(get_current_admin)],
    summary="Delete a custom RADIUS configuration (default returns 403)",
)
def delete_radius(
    config_id: int,
    handler: DeleteRadiusHandler = Depends(get_delete_handler),
):
    handler.handle(DeleteRadiusCommand(config_id=config_id))


@router.post(
    "/{config_id}/apply",
    response_model=ApplyRadiusResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Push the configuration to the selected ACTIVE devices",
)
def apply_radius(
    config_id: int,
    payload: ApplyRadiusRequest,
    handler: ApplyRadiusToDeviceHandler = Depends(get_apply_handler),
) -> ApplyRadiusResponse:
    return _apply_response(
        handler.handle(
            ApplyRadiusToDeviceCommand(
                config_id=config_id, device_ids=payload.device_ids
            )
        )
    )


@router.post(
    "/{config_id}/check",
    response_model=RadiusConfigResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Probe the server now (Status-Server) and return the new status",
)
def check_radius(
    config_id: int,
    handler: CheckRadiusHealthHandler = Depends(get_check_handler),
) -> RadiusConfigResponse:
    return _config_response(handler.handle_one(config_id))
