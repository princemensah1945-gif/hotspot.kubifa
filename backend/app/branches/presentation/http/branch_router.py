"""Admin branch routes, mounted at `/api/v1/branches`.

    POST /api/v1/branches
    GET  /api/v1/branches
    GET  /api/v1/branches/{branch_id}
    PUT  /api/v1/branches/{branch_id}
    DELETE /api/v1/branches/{branch_id}

All routes require an admin access token. A branch is disabled with
`PUT {"is_active": false}`. Hard deletion is only allowed while no plan or
voucher references the branch (otherwise the API responds 409).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Callable

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.branches.application.commands.create_branch import (
    CreateBranchCommand,
    CreateBranchHandler,
)
from app.branches.application.commands.delete_branch import (
    DeleteBranchCommand,
    DeleteBranchHandler,
)
from app.branches.application.commands.update_branch import (
    UpdateBranchCommand,
    UpdateBranchHandler,
)
from app.branches.application.dto import BranchDTO, BranchPage
from app.branches.domain.services.portal_identity import branch_portal_path
from app.branches.application.queries.get_branch import GetBranchHandler
from app.branches.application.queries.list_branches import (
    ListBranchesHandler,
    ListBranchesQuery,
)
from app.branches.domain.repositories.branch_repository import BranchRepository
from app.branches.infrastructure.persistence.sqlalchemy.branch_repo import (
    SqlAlchemyBranchRepository,
)
from app.core.config import get_settings
from app.dashboard.domain.value_objects.dashboard_metrics import SessionMetrics
from app.dashboard.presentation.http.dashboard_router import (
    get_live_session_metrics,
)
from app.devices.application.branch_queue import BranchQueueProvisioner
from app.devices.infrastructure.network.mikrotik_adapter import (
    MikroTikAdapterFactory,
)
from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
    SqlAlchemyDeviceRepository,
)
from app.shared.persistence.dependencies import get_db

router = APIRouter(prefix="/branches", tags=["branches"])


# ------------------------------------------------------------ composition ---
def get_branch_repository(session: Session = Depends(get_db)) -> BranchRepository:
    return SqlAlchemyBranchRepository(session)


def get_create_branch_handler(
    repository: BranchRepository = Depends(get_branch_repository),
) -> CreateBranchHandler:
    return CreateBranchHandler(repository)


def get_update_branch_handler(
    repository: BranchRepository = Depends(get_branch_repository),
) -> UpdateBranchHandler:
    return UpdateBranchHandler(repository)


def get_delete_branch_handler(
    repository: BranchRepository = Depends(get_branch_repository),
) -> DeleteBranchHandler:
    return DeleteBranchHandler(repository)


def get_list_branches_handler(
    repository: BranchRepository = Depends(get_branch_repository),
) -> ListBranchesHandler:
    return ListBranchesHandler(repository)


def get_get_branch_handler(
    repository: BranchRepository = Depends(get_branch_repository),
) -> GetBranchHandler:
    return GetBranchHandler(repository)


def get_branch_queue_sync(
    session: Session = Depends(get_db),
) -> Callable[[int], bool]:
    """Apply the branch's PCQ queue immediately after a branch edit."""
    repository = SqlAlchemyBranchRepository(session)
    provisioner = BranchQueueProvisioner(
        devices=SqlAlchemyDeviceRepository(session),
        adapter_factory=MikroTikAdapterFactory.from_settings(get_settings()),
    )

    def sync(branch_id: int) -> bool:
        branch = repository.get(branch_id)
        if branch is None:
            return False
        try:
            return provisioner.ensure_for_branch(branch)
        except Exception:  # noqa: BLE001 - saving the branch must still succeed
            return False

    return sync


def get_branch_queue_cleanup(
    session: Session = Depends(get_db),
) -> Callable[[int], bool]:
    """Remove the branch queue and its PCQ queue types after a delete."""
    provisioner = BranchQueueProvisioner(
        devices=SqlAlchemyDeviceRepository(session),
        adapter_factory=MikroTikAdapterFactory.from_settings(get_settings()),
    )

    def cleanup(branch_id: int) -> bool:
        try:
            return provisioner.remove_for_branch(branch_id)
        except Exception:  # noqa: BLE001 - deleting the branch must still succeed
            return False

    return cleanup


def get_branch_connected_devices(
    live_sessions: Callable[[], SessionMetrics] = Depends(
        get_live_session_metrics
    ),
) -> Callable[[int], int]:
    """Connected devices per branch, from the dashboard's cached snapshot.

    The dashboard already counts ACTIVE + IDLE + no-login + bypassed sessions
    per branch and keeps the result in a 10s Redis snapshot. Reading that same
    snapshot is what makes the registry's Capacity bar agree with the
    dashboard's Capacity card instead of always showing `0/max`.
    """

    def load(branch_id: int) -> int:
        try:
            return live_sessions().users_by_branch.get(branch_id, 0)
        except Exception:  # noqa: BLE001 - the registry must still render
            return 0

    return load


# ------------------------------------------------------------- contracts ---
class CreateBranchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=128)
    location: str = Field(min_length=1, max_length=128)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    subnet: str | None = Field(default=None, max_length=32)
    upload_capacity_mbps: float | None = Field(default=None, gt=0, le=100_000)
    download_capacity_mbps: float | None = Field(default=None, gt=0, le=100_000)
    # Per-user PCQ caps in Mbps (0 = equal dynamic sharing, no per-user cap).
    pcq_download_rate: float = Field(default=0, ge=0, le=100_000)
    pcq_upload_rate: float = Field(default=0, ge=0, le=100_000)
    # Total PCQ buffer in KiB (50 KiB per expected concurrent user).
    pcq_total_limit_kib: int = Field(default=15_000, ge=1, le=1_000_000)
    is_active: bool = True


class UpdateBranchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=128)
    location: str | None = Field(default=None, min_length=1, max_length=128)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    subnet: str | None = Field(default=None, max_length=32)
    upload_capacity_mbps: float | None = Field(default=None, gt=0, le=100_000)
    download_capacity_mbps: float | None = Field(default=None, gt=0, le=100_000)
    pcq_download_rate: float | None = Field(default=None, ge=0, le=100_000)
    pcq_upload_rate: float | None = Field(default=None, ge=0, le=100_000)
    pcq_total_limit_kib: int | None = Field(
        default=None, ge=1, le=1_000_000
    )
    is_active: bool | None = None

    @model_validator(mode="after")
    def _at_least_one_field(self) -> "UpdateBranchRequest":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        return self


class BranchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    location: str
    timezone: str
    hotspot_subnets: list[str]
    device_ip: str | None
    max_clients: int | None
    upload_capacity_mbps: float | None
    download_capacity_mbps: float | None
    pcq_download_rate: float = 0
    pcq_upload_rate: float = 0
    pcq_total_limit_kib: int = 15_000
    device_status: str
    is_active: bool
    created_at: datetime | None
    updated_at: datetime | None
    # Public portal URL identity.
    branch_slug: str = ""
    portal_key: str = ""
    portal_token: str = ""
    portal_url: str = ""
    # Devices currently connected on this branch's router, so the registry's
    # Capacity bar reads the same number as the dashboard card.
    active_sessions: int = 0
    free_trial_status: str = "UNKNOWN"
    free_trial_claims: int | None = None
    free_trial_daily_cap: int | None = None


class BranchSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total: int
    active: int
    inactive: int


class BranchListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[BranchResponse]
    total: int
    page: int
    page_size: int
    summary: BranchSummaryResponse


# --------------------------------------------------------------- routes ---
def _portal_url(dto: BranchDTO) -> str:
    base = get_settings().portal_base_url.rstrip("/")
    return f"{base}{branch_portal_path(dto.branch_slug, dto.portal_key)}"


def _with_portal_url(dto: BranchDTO) -> BranchDTO:
    return replace(dto, portal_url=_portal_url(dto))


@router.post(
    "",
    response_model=BranchResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_admin)],
    summary="Register a branch",
)
def create_branch(
    payload: CreateBranchRequest,
    handler: CreateBranchHandler = Depends(get_create_branch_handler),
    sync_queue: Callable[[int], bool] = Depends(get_branch_queue_sync),
) -> BranchResponse:
    dto = handler.handle(CreateBranchCommand(**payload.model_dump()))
    # Push the PCQ queue types + aggregate queue as soon as the branch exists.
    sync_queue(dto.id)
    return BranchResponse.model_validate(_with_portal_url(dto))


@router.get(
    "",
    response_model=BranchListResponse,
    dependencies=[Depends(get_current_admin)],
    summary="List branches with dashboard summary",
)
def list_branches(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    active_only: bool = Query(default=False),
    search: str | None = Query(default=None, max_length=128),
    handler: ListBranchesHandler = Depends(get_list_branches_handler),
    connected: Callable[[int], int] = Depends(get_branch_connected_devices),
) -> BranchListResponse:
    result = handler.handle(
        ListBranchesQuery(
            page=page, page_size=page_size, active_only=active_only, search=search
        )
    )
    return BranchListResponse.model_validate(
        BranchPage(
            items=[
                _with_portal_url(
                    replace(item, active_sessions=connected(item.id))
                )
                for item in result.items
            ],
            total=result.total,
            page=result.page,
            page_size=result.page_size,
            summary=result.summary,
        )
    )


@router.get(
    "/{branch_id}",
    response_model=BranchResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Fetch one branch",
)
def get_branch(
    branch_id: int,
    handler: GetBranchHandler = Depends(get_get_branch_handler),
    connected: Callable[[int], int] = Depends(get_branch_connected_devices),
) -> BranchResponse:
    dto = handler.handle(branch_id)
    return BranchResponse.model_validate(
        _with_portal_url(replace(dto, active_sessions=connected(branch_id)))
    )


@router.put(
    "/{branch_id}",
    response_model=BranchResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Edit a branch (disable with is_active=false)",
)
def update_branch(
    branch_id: int,
    payload: UpdateBranchRequest,
    handler: UpdateBranchHandler = Depends(get_update_branch_handler),
    sync_queue: Callable[[int], bool] = Depends(get_branch_queue_sync),
) -> BranchResponse:
    dto: BranchDTO = handler.handle(
        UpdateBranchCommand(
            branch_id=branch_id, **payload.model_dump(exclude_unset=True)
        )
    )
    # Apply the new backhaul/subnet to the router now instead of waiting for
    # the next periodic device-health task.
    sync_queue(branch_id)
    return BranchResponse.model_validate(_with_portal_url(dto))


@router.post(
    "/{branch_id}/portal-key/regenerate",
    response_model=BranchResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Regenerate a branch's 32-character public portal key",
)
@router.post(
    "/{branch_id}/portal/regenerate",
    response_model=BranchResponse,
    dependencies=[Depends(get_current_admin)],
    include_in_schema=False,
)
@router.post(
    "/{branch_id}/regenerate-portal-key",
    response_model=BranchResponse,
    dependencies=[Depends(get_current_admin)],
    include_in_schema=False,
)
def regenerate_portal_key(
    branch_id: int,
    repository: BranchRepository = Depends(get_branch_repository),
) -> BranchResponse:
    branch = repository.regenerate_portal_key(branch_id)
    return BranchResponse.model_validate(
        _with_portal_url(BranchDTO.from_entity(branch))
    )


@router.delete(
    "/{branch_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(get_current_admin)],
    summary="Delete a branch that has no plans or vouchers",
)
def delete_branch(
    branch_id: int,
    handler: DeleteBranchHandler = Depends(get_delete_branch_handler),
    cleanup_queue: Callable[[int], bool] = Depends(get_branch_queue_cleanup),
) -> Response:
    handler.handle(DeleteBranchCommand(branch_id=branch_id))
    # Best-effort router cleanup: drop the branch queue and its PCQ types.
    cleanup_queue(branch_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
