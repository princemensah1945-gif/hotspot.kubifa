"""Admin plan routes, mounted at `/api/v1/plans`.

    POST /api/v1/plans
    GET  /api/v1/plans
    PUT  /api/v1/plans/{plan_id}
    DELETE /api/v1/plans/{plan_id}

All routes require an admin access token (cookie or `Authorization: Bearer`).
A plan is disabled with `PUT {"is_active": false}`; hard deletion is only
allowed while no voucher references it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.branches.domain.repositories.branch_repository import BranchRepository
from app.branches.presentation.http.branch_router import get_branch_repository
from app.plans.application.commands.create_plan import (
    CreatePlanCommand,
    CreatePlanHandler,
)
from app.plans.application.commands.delete_plan import (
    DeletePlanCommand,
    DeletePlanHandler,
)
from app.plans.application.commands.update_plan import (
    UpdatePlanCommand,
    UpdatePlanHandler,
)
from app.plans.application.dto import PlanDTO
from app.plans.application.queries.list_plans import ListPlansHandler, ListPlansQuery
from app.plans.domain.repositories.plan_repository import PlanRepository
from app.plans.infrastructure.persistence.sqlalchemy.plan_repo import (
    SqlAlchemyPlanRepository,
)
from app.shared.persistence.dependencies import get_db

router = APIRouter(prefix="/plans", tags=["plans"])


def _validate_gb_limit(value: float | None) -> float | None:
    """Allow decimals like 7.7/8.2/0.5 (max 2 decimal places)."""
    if value is None:
        return None
    try:
        gb = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Enter a valid GB amount (e.g. 7.5).") from exc
    if not gb.is_finite() or not (0 < gb <= 1_000_000):
        raise ValueError("Enter a valid GB amount (e.g. 7.5).")
    if gb != gb.quantize(Decimal("0.01")):
        raise ValueError("Data limit can have at most 2 decimal places.")
    return float(gb)


# ------------------------------------------------------------ composition ---
def get_plan_repository(session: Session = Depends(get_db)) -> PlanRepository:
    return SqlAlchemyPlanRepository(session)


def get_create_plan_handler(
    repository: PlanRepository = Depends(get_plan_repository),
    branches: BranchRepository = Depends(get_branch_repository),
) -> CreatePlanHandler:
    return CreatePlanHandler(repository, branches)


def get_update_plan_handler(
    repository: PlanRepository = Depends(get_plan_repository),
    branches: BranchRepository = Depends(get_branch_repository),
) -> UpdatePlanHandler:
    return UpdatePlanHandler(repository, branches)


def get_delete_plan_handler(
    repository: PlanRepository = Depends(get_plan_repository),
) -> DeletePlanHandler:
    return DeletePlanHandler(repository)


def get_list_plans_handler(
    repository: PlanRepository = Depends(get_plan_repository),
) -> ListPlansHandler:
    return ListPlansHandler(repository)


# ------------------------------------------------------------- contracts ---
class CreatePlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    branch_id: int = Field(gt=0, description="Branch that sells this plan.")
    name: str = Field(min_length=1, max_length=128)
    price_minor: int = Field(ge=0, description="Price in minor units (pesewas).")
    currency: str = Field(default="GHS", min_length=3, max_length=3)
    billing_cycle: Literal["HOURS", "DAYS"]
    duration: int = Field(gt=0, le=3650)
    expiry_days: int = Field(default=30, ge=1, le=3650)
    upload_speed_mbps: float = Field(gt=0, le=100_000)
    download_speed_mbps: float = Field(gt=0, le=100_000)
    max_devices: int = Field(default=1, ge=1, le=100)
    is_active: bool = True
    plan_type: Literal["PAID", "FREE_TRIAL"] = "PAID"
    after_trial_policy: Literal["CHARGE", "CUT_OFF", "RUN_DOWN"] = "CUT_OFF"
    trial_daily_cap: int = Field(default=50, ge=1, le=100_000)
    trial_cooldown_hours: int = Field(default=24, ge=0, le=8_760)
    idle_timeout_minutes: int | None = Field(default=None, ge=1, le=10_080)
    data_limit_gb: float | None = Field(default=None, gt=0, le=1_000_000)
    burst_enabled: bool = False
    burst_multiplier: Literal[2, 3, 5, 10] | None = None
    burst_upload_mbps: float | None = Field(default=None, gt=0, le=1_000_000)
    burst_download_mbps: float | None = Field(default=None, gt=0, le=1_000_000)
    burst_threshold_upload_mbps: float | None = Field(
        default=None, gt=0, le=1_000_000
    )
    burst_threshold_download_mbps: float | None = Field(
        default=None, gt=0, le=1_000_000
    )
    burst_time_seconds: int | None = Field(default=None, ge=1, le=86_400)
    fup_enabled: bool = False
    fup_trigger_gb: int | None = Field(default=None, ge=1, le=1_000_000)
    fup_reduced_upload_mbps: float | None = Field(default=None, gt=0, le=100_000)
    fup_reduced_download_mbps: float | None = Field(default=None, gt=0, le=100_000)

    @field_validator("data_limit_gb")
    @classmethod
    def _check_data_limit_gb(cls, value: float | None) -> float | None:
        return _validate_gb_limit(value)


class UpdatePlanRequest(BaseModel):
    """Partial update; omitted fields are left untouched."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=128)
    price_minor: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    billing_cycle: Literal["HOURS", "DAYS"] | None = None
    duration: int | None = Field(default=None, gt=0, le=3650)
    expiry_days: int | None = Field(default=None, ge=1, le=3650)
    upload_speed_mbps: float | None = Field(default=None, gt=0, le=100_000)
    download_speed_mbps: float | None = Field(default=None, gt=0, le=100_000)
    max_devices: int | None = Field(default=None, ge=1, le=100)
    is_active: bool | None = Field(
        default=None,
        description="Set to false to disable the plan for new purchases/vouchers.",
    )
    plan_type: Literal["PAID", "FREE_TRIAL"] | None = None
    after_trial_policy: Literal["CHARGE", "CUT_OFF", "RUN_DOWN"] | None = None
    trial_daily_cap: int | None = Field(default=None, ge=1, le=100_000)
    trial_cooldown_hours: int | None = Field(default=None, ge=0, le=8_760)
    idle_timeout_minutes: int | None = Field(default=None, ge=1, le=10_080)
    data_limit_gb: float | None = Field(default=None, gt=0, le=1_000_000)
    burst_enabled: bool | None = None
    burst_multiplier: Literal[2, 3, 5, 10] | None = None
    burst_upload_mbps: float | None = Field(default=None, gt=0, le=1_000_000)
    burst_download_mbps: float | None = Field(default=None, gt=0, le=1_000_000)
    burst_threshold_upload_mbps: float | None = Field(
        default=None, gt=0, le=1_000_000
    )
    burst_threshold_download_mbps: float | None = Field(
        default=None, gt=0, le=1_000_000
    )
    burst_time_seconds: int | None = Field(default=None, ge=1, le=86_400)
    fup_enabled: bool | None = None
    fup_trigger_gb: int | None = Field(default=None, ge=1, le=1_000_000)
    fup_reduced_upload_mbps: float | None = Field(default=None, gt=0, le=100_000)
    fup_reduced_download_mbps: float | None = Field(default=None, gt=0, le=100_000)

    @field_validator("data_limit_gb")
    @classmethod
    def _check_data_limit_gb(cls, value: float | None) -> float | None:
        return _validate_gb_limit(value)

    @model_validator(mode="after")
    def _at_least_one_field(self) -> "UpdatePlanRequest":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        return self


class PlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    branch_id: int
    name: str
    price_minor: int
    currency: str
    billing_cycle: str
    duration: int
    expiry_days: int
    upload_speed_mbps: float
    download_speed_mbps: float
    max_devices: int
    is_active: bool
    plan_type: str
    after_trial_policy: str
    trial_daily_cap: int
    trial_cooldown_hours: int
    idle_timeout_minutes: int | None
    data_limit_gb: float | None
    burst_enabled: bool
    burst_multiplier: int | None
    burst_upload_mbps: float | None
    burst_download_mbps: float | None
    burst_threshold_upload_mbps: float | None
    burst_threshold_download_mbps: float | None
    burst_time_seconds: int | None
    fup_enabled: bool
    fup_trigger_gb: int | None
    fup_reduced_upload_mbps: float | None
    fup_reduced_download_mbps: float | None
    created_at: datetime | None
    updated_at: datetime | None


class PlanSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total: int
    active: int
    inactive: int


class PlanListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[PlanResponse]
    total: int
    page: int
    page_size: int
    summary: PlanSummaryResponse


# --------------------------------------------------------------- routes ---
@router.post(
    "",
    response_model=PlanResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_admin)],
    summary="Create a plan",
)
def create_plan(
    payload: CreatePlanRequest,
    handler: CreatePlanHandler = Depends(get_create_plan_handler),
) -> PlanResponse:
    dto = handler.handle(CreatePlanCommand(**payload.model_dump()))
    return PlanResponse.model_validate(dto)


@router.get(
    "",
    response_model=PlanListResponse,
    dependencies=[Depends(get_current_admin)],
    summary="List plans (admin view)",
)
def list_plans(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    active_only: bool = Query(default=False),
    branch_id: int | None = Query(default=None, ge=1),
    handler: ListPlansHandler = Depends(get_list_plans_handler),
) -> PlanListResponse:
    result = handler.handle(
        ListPlansQuery(
            page=page,
            page_size=page_size,
            active_only=active_only,
            branch_id=branch_id,
        )
    )
    return PlanListResponse.model_validate(result)


@router.put(
    "/{plan_id}",
    response_model=PlanResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Edit a plan (disable with is_active=false)",
)
def update_plan(
    plan_id: int,
    payload: UpdatePlanRequest,
    handler: UpdatePlanHandler = Depends(get_update_plan_handler),
) -> PlanResponse:
    dto: PlanDTO = handler.handle(
        UpdatePlanCommand(
            plan_id=plan_id, **payload.model_dump(exclude_unset=True)
        )
    )
    return PlanResponse.model_validate(dto)


@router.delete(
    "/{plan_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(get_current_admin)],
    summary="Delete a plan that has no voucher batches or vouchers",
)
def delete_plan(
    plan_id: int,
    handler: DeletePlanHandler = Depends(get_delete_plan_handler),
) -> Response:
    handler.handle(DeletePlanCommand(plan_id=plan_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
