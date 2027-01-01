"""Hotspot template management HTTP layer, mounted at `/api/v1/templates`.

    GET    /templates                list every template
    GET    /templates/{id}           one template (raw + injected)
    POST   /templates                create a custom template
    PUT    /templates/{id}           edit name and/or content
    DELETE /templates/{id}           delete a custom template (403 for defaults)
    POST   /templates/{id}/apply     push to one or more ACTIVE devices
"""

from __future__ import annotations

import logging
import os
from datetime import datetime

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.admin.models import AdminUser
from app.alerts.domain.services.alert_service import AlertService
from app.alerts.infrastructure.persistence.sqlalchemy.alert_repo import (
    SqlAlchemyAlertRepository,
)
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
from app.branches.domain.repositories.branch_repository import BranchRepository
from app.branches.presentation.http.branch_router import get_branch_repository
from app.templates.domain.exceptions import TemplateForbidden
from app.templates.domain.repositories.template_repository import TemplateRepository
from app.templates.infrastructure.persistence.sqlalchemy.template_repo import (
    SqlAlchemyTemplateRepository,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/templates", tags=["templates"])


# ------------------------------------------------------------ composition ---
def portal_base_url() -> str:
    """The URL injected into templates on the way to the router.

    `PORTAL_BASE_URL` from the environment is authoritative (requirement), with
    the typed settings value as a fallback for tests.
    """
    from app.shared.template_security import (
        TemplateSecurityError,
        validate_portal_base_url,
    )
    from app.templates.domain.exceptions import InvalidTemplate

    raw = (os.getenv("PORTAL_BASE_URL") or get_settings().portal_base_url).strip()
    try:
        return validate_portal_base_url(
            raw, allow_local_http=not get_settings().is_production
        )
    except TemplateSecurityError as exc:
        raise InvalidTemplate(str(exc)) from exc


def get_template_repository(session: Session = Depends(get_db)) -> TemplateRepository:
    return SqlAlchemyTemplateRepository(session)


def get_template_editor(
    admin: AdminUser = Depends(get_current_admin),
) -> AdminUser:
    """Restrict template edits to the configured trusted-admin allowlist."""
    allowed = get_settings().template_editor_email_list
    if allowed and admin.email.lower() not in allowed:
        raise TemplateForbidden()
    return admin


def get_device_repository(session: Session = Depends(get_db)) -> DeviceRepository:
    return SqlAlchemyDeviceRepository(session)


def get_transfer_factory() -> FileTransferFactoryImpl:
    return FileTransferFactoryImpl.from_settings(get_settings())


def get_alert_service(session: Session = Depends(get_db)) -> AlertService:
    return AlertService(repository=SqlAlchemyAlertRepository(session))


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
    branches: BranchRepository = Depends(get_branch_repository),
    transfer_factory: FileTransferFactoryImpl = Depends(get_transfer_factory),
    alerts: AlertService = Depends(get_alert_service),
) -> ApplyTemplateToDeviceHandler:
    return ApplyTemplateToDeviceHandler(
        template_repository=repository,
        device_repository=devices,
        transfer_factory=transfer_factory,
        portal_base_url=portal_base_url(),
        branch_repository=branches,
        alert_service=alerts,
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
    summary="Create a custom hotspot template",
)
def create_template(
    payload: CreateTemplateRequest,
    handler: CreateTemplateHandler = Depends(get_create_handler),
    admin: AdminUser = Depends(get_template_editor),
) -> TemplateResponse:
    dto = handler.handle(
        CreateTemplateCommand(
            name=payload.name,
            filename=payload.filename,
            content=payload.content,
        )
    )
    logger.info(
        "template_audit action=create admin_id=%s admin_email=%s template_id=%s filename=%s hash=%s",
        admin.id,
        admin.email,
        dto.id,
        dto.filename,
        dto.hash,
    )
    return _template_response(dto)


@router.put(
    "/{template_id}",
    response_model=TemplateResponse,
    summary="Edit a hotspot template",
)
def update_template(
    template_id: int,
    payload: UpdateTemplateRequest,
    handler: UpdateTemplateHandler = Depends(get_update_handler),
    admin: AdminUser = Depends(get_template_editor),
) -> TemplateResponse:
    dto = handler.handle(
        UpdateTemplateCommand(
            template_id=template_id,
            name=payload.name,
            content=payload.content,
        )
    )
    logger.info(
        "template_audit action=update admin_id=%s admin_email=%s template_id=%s filename=%s hash=%s",
        admin.id,
        admin.email,
        dto.id,
        dto.filename,
        dto.hash,
    )
    return _template_response(dto)


@router.delete(
    "/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a custom hotspot template (defaults return 403)",
)
def delete_template(
    template_id: int,
    handler: DeleteTemplateHandler = Depends(get_delete_handler),
    admin: AdminUser = Depends(get_template_editor),
):
    handler.handle(DeleteTemplateCommand(template_id=template_id))
    logger.info(
        "template_audit action=delete admin_id=%s admin_email=%s template_id=%s",
        admin.id,
        admin.email,
        template_id,
    )


@router.post(
    "/{template_id}/apply",
    response_model=ApplyResultResponse,
    summary="Inject PORTAL_BASE_URL and push to the selected ACTIVE devices",
)
def apply_template(
    template_id: int,
    payload: ApplyTemplateRequest,
    handler: ApplyTemplateToDeviceHandler = Depends(get_apply_handler),
    admin: AdminUser = Depends(get_template_editor),
) -> ApplyResultResponse:
    dto = handler.handle(
        ApplyTemplateToDeviceCommand(
            template_id=template_id, device_ids=payload.device_ids
        )
    )
    logger.info(
        "template_audit action=apply admin_id=%s admin_email=%s template_id=%s devices=%s applied=%s",
        admin.id,
        admin.email,
        template_id,
        payload.device_ids,
        dto.applied,
    )
    return _apply_response(dto)
