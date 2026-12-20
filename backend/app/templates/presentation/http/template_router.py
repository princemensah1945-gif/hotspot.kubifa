"""Hotspot template management HTTP layer, mounted at `/api/v1/templates`.

    GET    /templates                list every template
    GET    /templates/{id}           one template (raw + injected)
    POST   /templates                create a custom template
    PUT    /templates/{id}           edit name and/or content
    DELETE /templates/{id}           delete a custom template (403 for defaults)
    POST   /templates/{id}/apply     push to one or more ACTIVE devices
"""

from __future__ import annotations

import os
from datetime import datetime

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.core.config import get_settings
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.infrastructure.network.file_transfer import FileTransferFactoryImpl
from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
    SqlAlchemyDeviceRepository,
)
from app.shared.persistence.dependencies import get_db
from app.templates.application.commands.apply_template_to_device import (
    ApplyTemplateToDeviceCommand,
    ApplyTemplateToDeviceHandler,
)
from app.templates.application.commands.create_template import (
    CreateTemplateCommand,
    CreateTemplateHandler,
)
from app.templates.application.commands.delete_template import (
    DeleteTemplateCommand,
    DeleteTemplateHandler,
)
from app.templates.application.commands.update_template import (
    UpdateTemplateCommand,
    UpdateTemplateHandler,
)
from app.templates.application.dto import (
    TemplateApplyResultDTO,
    TemplateDTO,
)
from app.templates.application.queries.list_templates import (
    GetTemplateHandler,
    GetTemplateQuery,
    ListTemplatesHandler,
)
from app.templates.domain.repositories.template_repository import TemplateRepository
from app.templates.infrastructure.persistence.sqlalchemy.template_repo import (
    SqlAlchemyTemplateRepository,
)

router = APIRouter(prefix="/templates", tags=["templates"])


# ------------------------------------------------------------ composition ---
def portal_base_url() -> str:
    """The URL injected into templates on the way to the router.

    `PORTAL_BASE_URL` from the environment is authoritative (requirement), with
    the typed settings value as a fallback for tests.
    """
    return (os.getenv("PORTAL_BASE_URL") or get_settings().portal_base_url).strip()


def get_template_repository(session: Session = Depends(get_db)) -> TemplateRepository:
    return SqlAlchemyTemplateRepository(session)


def get_device_repository(session: Session = Depends(get_db)) -> DeviceRepository:
    return SqlAlchemyDeviceRepository(session)


def get_transfer_factory() -> FileTransferFactoryImpl:
    return FileTransferFactoryImpl.from_settings(get_settings())


def get_list_handler(
    repository: TemplateRepository = Depends(get_template_repository),
) -> ListTemplatesHandler:
    return ListTemplatesHandler(
        repository=repository, portal_base_url=portal_base_url()
    )


def get_detail_handler(
    repository: TemplateRepository = Depends(get_template_repository),
) -> GetTemplateHandler:
    return GetTemplateHandler(
        repository=repository, portal_base_url=portal_base_url()
    )


def get_create_handler(
    repository: TemplateRepository = Depends(get_template_repository),
) -> CreateTemplateHandler:
    return CreateTemplateHandler(
        repository=repository, portal_base_url=portal_base_url()
    )


def get_update_handler(
    repository: TemplateRepository = Depends(get_template_repository),
) -> UpdateTemplateHandler:
    return UpdateTemplateHandler(
        repository=repository, portal_base_url=portal_base_url()
    )


def get_delete_handler(
    repository: TemplateRepository = Depends(get_template_repository),
) -> DeleteTemplateHandler:
    return DeleteTemplateHandler(repository=repository)


def get_apply_handler(
    repository: TemplateRepository = Depends(get_template_repository),
    devices: DeviceRepository = Depends(get_device_repository),
    transfer_factory: FileTransferFactoryImpl = Depends(get_transfer_factory),
) -> ApplyTemplateToDeviceHandler:
    return ApplyTemplateToDeviceHandler(
        template_repository=repository,
        device_repository=devices,
        transfer_factory=transfer_factory,
        portal_base_url=portal_base_url(),
    )


# -------------------------------------------------------------- contracts ---
class TemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    filename: str
    content: str
    rendered: str
    is_default: bool
    hash: str
    md5: str
    byte_size: int
    line_count: int
    placeholder_count: int
    created_at: datetime | None
    updated_at: datetime | None


class CreateTemplateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    filename: str = Field(min_length=1, max_length=120)
    content: str


class UpdateTemplateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    content: str | None = None


class ApplyTemplateRequest(BaseModel):
    device_ids: list[int] = Field(min_length=1)


class ApplyTargetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int
    host_ip: str
    ok: bool
    bytes_written: int
    error: str | None


class ApplyResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    template_id: int
    filename: str
    portal_base_url: str
    applied: int
    results: list[ApplyTargetResponse]


def _template_response(dto: TemplateDTO) -> TemplateResponse:
    return TemplateResponse.model_validate(dto)


def _apply_response(dto: TemplateApplyResultDTO) -> ApplyResultResponse:
    return ApplyResultResponse(
        template_id=dto.template_id,
        filename=dto.filename,
        portal_base_url=dto.portal_base_url,
        applied=dto.applied,
        results=[
            ApplyTargetResponse.model_validate(item) for item in dto.results
        ],
    )


# ----------------------------------------------------------------- routes ---
@router.get(
    "",
    response_model=list[TemplateResponse],
    dependencies=[Depends(get_current_admin)],
    summary="List hotspot templates",
)
def list_templates(
    handler: ListTemplatesHandler = Depends(get_list_handler),
) -> list[TemplateResponse]:
    return [_template_response(dto) for dto in handler.handle()]


@router.get(
    "/{template_id}",
    response_model=TemplateResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Read one hotspot template",
)
def get_template(
    template_id: int,
    handler: GetTemplateHandler = Depends(get_detail_handler),
) -> TemplateResponse:
    return _template_response(handler.handle(GetTemplateQuery(template_id=template_id)))


@router.post(
    "",
    response_model=TemplateResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_admin)],
    summary="Create a custom hotspot template",
)
def create_template(
    payload: CreateTemplateRequest,
    handler: CreateTemplateHandler = Depends(get_create_handler),
) -> TemplateResponse:
    return _template_response(
        handler.handle(
            CreateTemplateCommand(
                name=payload.name,
                filename=payload.filename,
                content=payload.content,
            )
        )
    )


@router.put(
    "/{template_id}",
    response_model=TemplateResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Edit a hotspot template",
)
def update_template(
    template_id: int,
    payload: UpdateTemplateRequest,
    handler: UpdateTemplateHandler = Depends(get_update_handler),
) -> TemplateResponse:
    return _template_response(
        handler.handle(
            UpdateTemplateCommand(
                template_id=template_id,
                name=payload.name,
                content=payload.content,
            )
        )
    )


@router.delete(
    "/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(get_current_admin)],
    summary="Delete a custom hotspot template (defaults return 403)",
)
def delete_template(
    template_id: int,
    handler: DeleteTemplateHandler = Depends(get_delete_handler),
):
    handler.handle(DeleteTemplateCommand(template_id=template_id))


@router.post(
    "/{template_id}/apply",
    response_model=ApplyResultResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Inject PORTAL_BASE_URL and push to the selected ACTIVE devices",
)
def apply_template(
    template_id: int,
    payload: ApplyTemplateRequest,
    handler: ApplyTemplateToDeviceHandler = Depends(get_apply_handler),
) -> ApplyResultResponse:
    return _apply_response(
        handler.handle(
            ApplyTemplateToDeviceCommand(
                template_id=template_id, device_ids=payload.device_ids
            )
        )
    )
