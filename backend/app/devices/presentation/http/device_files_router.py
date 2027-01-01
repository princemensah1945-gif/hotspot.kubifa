"""Hotspot template routes, mounted at `/api/v1/devices`.

    GET  /devices/{id}/files                          local list (+ live optional)
    GET  /devices/{id}/files/local/{filename}         the backend's template
    GET  /devices/{id}/files/hotspot/{filename}       the LIVE file on the router
    POST /devices/{id}/files/hotspot/{filename}       inject PORTAL_BASE_URL + upload

The UI flow these support:

    list -> GET local -> (editor) -> GET live -> diff -> POST upload

Upload is only reachable from the diff view; it always sends the *local* file
with the portal URL injected server-side, so what is compared is what is pushed.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.alerts.domain.services.alert_service import AlertService
from app.alerts.infrastructure.persistence.sqlalchemy.alert_repo import (
    SqlAlchemyAlertRepository,
)
from app.branches.domain.repositories.branch_repository import BranchRepository
from app.branches.presentation.http.branch_router import get_branch_repository
from app.core.config import get_settings
from app.devices.application.commands.upload_template import (
    UploadTemplateCommand,
    UploadTemplateHandler,
)
from app.devices.application.queries.template_comparison import (
    CompareHotspotFileQuery,
    CompareHotspotFilesHandler,
    CompareHotspotFilesQuery,
    LocalTemplateSnapshot,
    TemplateComparisonDTO,
)
from app.devices.application.queries.templates import (
    GetLiveTemplateHandler,
    GetLiveTemplateQuery,
    GetLocalTemplateHandler,
    GetLocalTemplateQuery,
    ListTemplatesHandler,
    ListTemplatesQuery,
)
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.template_repository import TemplateRepository
from app.devices.domain.services.template_service import TemplateService
from app.devices.infrastructure.network.file_transfer import FileTransferFactoryImpl
from app.devices.infrastructure.persistence.filesystem.template_repo import (
    FileSystemTemplateRepository,
)
from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
    SqlAlchemyDeviceRepository,
)
from app.shared.persistence.dependencies import get_db

router = APIRouter(prefix="/devices", tags=["devices"])


# ------------------------------------------------------------ composition ---
def get_device_repository(session: Session = Depends(get_db)) -> DeviceRepository:
    return SqlAlchemyDeviceRepository(session)


def get_alert_service(session: Session = Depends(get_db)) -> AlertService:
    return AlertService(repository=SqlAlchemyAlertRepository(session))


def get_template_repository() -> TemplateRepository:
    return FileSystemTemplateRepository()


def get_file_transfer_factory() -> FileTransferFactoryImpl:
    return FileTransferFactoryImpl.from_settings(get_settings())


def get_template_service(
    template_repository: TemplateRepository = Depends(get_template_repository),
    transfer_factory: FileTransferFactoryImpl = Depends(get_file_transfer_factory),
    branches: BranchRepository = Depends(get_branch_repository),
) -> TemplateService:
    return TemplateService(
        repository=template_repository,
        transfer_factory=transfer_factory,
        portal_base_url=portal_base_url(),
        branch_repository=branches,
    )


def portal_base_url() -> str:
    """`PORTAL_BASE_URL` from the environment, the value injected on upload."""
    return get_settings().portal_base_url


def get_list_templates_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    template_service: TemplateService = Depends(get_template_service),
) -> ListTemplatesHandler:
    return ListTemplatesHandler(
        device_repository=device_repository, template_service=template_service
    )


def get_local_template_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    template_service: TemplateService = Depends(get_template_service),
) -> GetLocalTemplateHandler:
    return GetLocalTemplateHandler(
        device_repository=device_repository, template_service=template_service
    )


def get_live_template_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    template_service: TemplateService = Depends(get_template_service),
) -> GetLiveTemplateHandler:
    return GetLiveTemplateHandler(
        device_repository=device_repository, template_service=template_service
    )


def get_upload_template_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    template_service: TemplateService = Depends(get_template_service),
    alerts: AlertService = Depends(get_alert_service),
) -> UploadTemplateHandler:
    return UploadTemplateHandler(
        device_repository=device_repository,
        template_service=template_service,
        alert_service=alerts,
    )


def get_local_template_provider() -> Callable[[], list[LocalTemplateSnapshot]]:
    """Local side of the diff: the templates shipped in the codebase.

    The router is compared against `app/templates/hotspot/public/`, not the
    editable DB catalogue, so the comparison always answers "what would this
    build deploy?".
    """

    def provide() -> list[LocalTemplateSnapshot]:
        files = FileSystemTemplateRepository()
        snapshots: list[LocalTemplateSnapshot] = []
        for filename in files.list():
            try:
                content = files.read(filename).content
            except Exception:  # noqa: BLE001 - one bad file must not hide the rest
                continue
            snapshots.append(
                LocalTemplateSnapshot(
                    template_id=None,
                    name=filename,
                    filename=filename,
                    content=content,
                )
            )
        return snapshots

    return provide


def get_compare_files_handler(
    device_repository: DeviceRepository = Depends(get_device_repository),
    local_provider: Callable[[], list[LocalTemplateSnapshot]] = Depends(
        get_local_template_provider
    ),
    transfer_factory: FileTransferFactoryImpl = Depends(get_file_transfer_factory),
    branches: BranchRepository = Depends(get_branch_repository),
    alerts: AlertService = Depends(get_alert_service),
) -> CompareHotspotFilesHandler:
    return CompareHotspotFilesHandler(
        device_repository=device_repository,
        local_provider=local_provider,
        transfer_factory=transfer_factory,
        portal_base_url=portal_base_url(),
        branch_repository=branches,
        alert_service=alerts,
    )


# ------------------------------------------------------------- contracts ---
class TemplateCatalogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    local: list[str]
    live: list[str] | None
    live_error: str | None


class LocalTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    filename: str
    content: str
    rendered: str
    portal_base_url: str
    byte_size: int
    line_count: int
    placeholder_count: int


class LiveTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    filename: str
    content: str
    byte_size: int
    line_count: int
    transfer_protocol: str


class TemplateUploadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    filename: str
    bytes_written: int
    portal_base_url: str
    placeholder_count: int
    uploaded_at: datetime


class TemplateComparisonResponse(BaseModel):
    """One Local-vs-Live row: status + both hashes + both contents."""

    model_config = ConfigDict(from_attributes=True)

    filename: str
    name: str
    template_id: int | None
    #: MATCH / MISMATCH / MISSING.
    status: str
    local_content: str
    local_rendered: str
    local_hash: str
    local_md5: str
    live_content: str | None
    live_hash: str | None
    live_md5: str | None
    live_error: str | None
    local_bytes: int
    live_bytes: int | None


class ApplyTemplateFileRequest(BaseModel):
    """Body of POST /devices/{id}/files/apply."""

    filename: str = Field(min_length=1, max_length=120)


def _comparison_response(dto: TemplateComparisonDTO) -> TemplateComparisonResponse:
    return TemplateComparisonResponse.model_validate(dto)


# --------------------------------------------------------------- routes ---
@router.get(
    "/{device_id}/files",
    response_model=TemplateCatalogResponse,
    dependencies=[Depends(get_current_admin)],
    summary="List local hotspot templates (and optionally the router's)",
)
def list_templates(
    device_id: int,
    include_live: bool = Query(
        default=False, description="Also ask the router for its file list."
    ),
    handler: ListTemplatesHandler = Depends(get_list_templates_handler),
) -> TemplateCatalogResponse:
    return TemplateCatalogResponse.model_validate(
        handler.handle(ListTemplatesQuery(device_id=device_id, include_live=include_live))
    )


@router.get(
    "/{device_id}/files/hotspot",
    response_model=list[TemplateComparisonResponse],
    dependencies=[Depends(get_current_admin)],
    summary="Compare every local template with the live file (MATCH/MISMATCH/MISSING)",
)
def compare_hotspot_files(
    device_id: int,
    handler: CompareHotspotFilesHandler = Depends(get_compare_files_handler),
) -> list[TemplateComparisonResponse]:
    return [
        _comparison_response(dto)
        for dto in handler.handle(CompareHotspotFilesQuery(device_id=device_id))
    ]


@router.get(
    "/{device_id}/files/hotspot/{filename}/compare",
    response_model=TemplateComparisonResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Compare one local template with the live file",
)
def compare_hotspot_file(
    device_id: int,
    filename: str,
    handler: CompareHotspotFilesHandler = Depends(get_compare_files_handler),
) -> TemplateComparisonResponse:
    return _comparison_response(
        handler.handle_one(
            CompareHotspotFileQuery(device_id=device_id, filename=filename)
        )
    )


@router.get(
    "/{device_id}/files/compare",
    response_model=TemplateComparisonResponse | list[TemplateComparisonResponse],
    dependencies=[Depends(get_current_admin)],
    summary="Compare codebase templates with the live router files (MD5 + SHA-256)",
)
def compare_files(
    device_id: int,
    filename: str | None = Query(
        default=None, description="Compare one template; omit to compare all."
    ),
    handler: CompareHotspotFilesHandler = Depends(get_compare_files_handler),
) -> TemplateComparisonResponse | list[TemplateComparisonResponse]:
    if filename:
        return _comparison_response(
            handler.handle_one(
                CompareHotspotFileQuery(device_id=device_id, filename=filename)
            )
        )
    return [
        _comparison_response(dto)
        for dto in handler.handle(CompareHotspotFilesQuery(device_id=device_id))
    ]


@router.get(
    "/{device_id}/files/local/{filename}",
    response_model=LocalTemplateResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Read a local hotspot template (raw + portal URL injected)",
)
def get_local_template(
    device_id: int,
    filename: str,
    handler: GetLocalTemplateHandler = Depends(get_local_template_handler),
) -> LocalTemplateResponse:
    return LocalTemplateResponse.model_validate(
        handler.handle(
            GetLocalTemplateQuery(device_id=device_id, filename=filename)
        )
    )


@router.get(
    "/{device_id}/files/hotspot/{filename}",
    response_model=LiveTemplateResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Download the live template from the router over FTP/SFTP",
)
def get_live_template(
    device_id: int,
    filename: str,
    handler: GetLiveTemplateHandler = Depends(get_live_template_handler),
) -> LiveTemplateResponse:
    return LiveTemplateResponse.model_validate(
        handler.handle(
            GetLiveTemplateQuery(device_id=device_id, filename=filename)
        )
    )


@router.post(
    "/{device_id}/files/hotspot/{filename}",
    response_model=TemplateUploadResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Inject PORTAL_BASE_URL into the local template and upload it",
)
def upload_template(
    device_id: int,
    filename: str,
    handler: UploadTemplateHandler = Depends(get_upload_template_handler),
) -> TemplateUploadResponse:
    return TemplateUploadResponse.model_validate(
        handler.handle(UploadTemplateCommand(device_id=device_id, filename=filename))
    )


@router.post(
    "/{device_id}/files/apply",
    response_model=TemplateUploadResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Inject PORTAL_BASE_URL into a codebase template and upload it to the router",
)
def apply_template_file(
    device_id: int,
    payload: ApplyTemplateFileRequest,
    handler: UploadTemplateHandler = Depends(get_upload_template_handler),
) -> TemplateUploadResponse:
    return TemplateUploadResponse.model_validate(
        handler.handle(
            UploadTemplateCommand(device_id=device_id, filename=payload.filename)
        )
    )
