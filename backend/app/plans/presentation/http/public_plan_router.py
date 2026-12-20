"""Public plan catalogue, mounted at `/api/v1/public/plans`.

No authentication: the captive portal lists the plans a customer can buy.
Only active plans are ever exposed here.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from app.plans.application.queries.list_plans import ListPlansHandler, ListPlansQuery
from app.plans.presentation.http.plan_router import get_list_plans_handler

router = APIRouter(prefix="/public/plans", tags=["public-plans"])


class PublicPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    branch_id: int
    name: str
    price_minor: int
    currency: str
    billing_cycle: str
    duration: int
    upload_speed_mbps: int
    download_speed_mbps: int
    max_devices: int


class PublicPlanListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[PublicPlanResponse]
    total: int
    page: int
    page_size: int


@router.get(
    "",
    response_model=PublicPlanListResponse,
    summary="Active plans available in the captive portal",
)
def list_public_plans(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    branch_id: int | None = Query(
        default=None, ge=1, description="Filter the portal catalogue by branch."
    ),
    handler: ListPlansHandler = Depends(get_list_plans_handler),
) -> PublicPlanListResponse:
    result = handler.handle(
        ListPlansQuery(
            page=page,
            page_size=page_size,
            active_only=True,
            branch_id=branch_id,
        )
    )
    return PublicPlanListResponse.model_validate(result)
