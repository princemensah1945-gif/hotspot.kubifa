"""Public plan catalogue, mounted at `/api/v1/public/plans`.

No authentication: the captive portal lists the plans a customer can buy.
Only active plans are ever exposed here.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict

from app.plans.application.queries.list_plans import ListPlansHandler, ListPlansQuery
from app.plans.presentation.http.plan_router import get_list_plans_handler
from app.shared.customer_auth import (
    CUSTOMER_SESSION_COOKIE,
    verify_customer_token,
)
from app.shared.clock import utcnow
from app.vouchers.domain.repositories.voucher_repository import VoucherRepository
from app.vouchers.presentation.http.voucher_router import get_voucher_repository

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
    expiry_days: int = 30
    upload_speed_mbps: int
    download_speed_mbps: int
    max_devices: int
    plan_type: str
    idle_timeout_minutes: int | None
    data_limit_gb: int | None
    fup_enabled: bool
    fup_trigger_gb: int | None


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
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    branch_id: int | None = Query(
        default=None, ge=1, description="Filter the portal catalogue by branch."
    ),
    handler: ListPlansHandler = Depends(get_list_plans_handler),
    vouchers: VoucherRepository = Depends(get_voucher_repository),
) -> PublicPlanListResponse:
    result = handler.handle(
        ListPlansQuery(
            page=page,
            page_size=page_size,
            active_only=True,
            branch_id=branch_id,
        )
    )
    hide_trial = _trial_available_to_customer(request, vouchers)
    items = [
        item
        for item in result.items
        if not (hide_trial and str(item.plan_type).upper() == "FREE_TRIAL")
    ]
    return PublicPlanListResponse(
        items=[PublicPlanResponse.model_validate(item) for item in items],
        total=len(items) if hide_trial else result.total,
        page=result.page,
        page_size=result.page_size,
    )


def _trial_available_to_customer(
    request: Request, vouchers: VoucherRepository
) -> bool:
    """An expired/deactivated trial identity only sees paid packages."""
    session = verify_customer_token(request.cookies.get(CUSTOMER_SESSION_COOKIE))
    if session is None:
        return False
    voucher = vouchers.get_by_id(int(session.get("voucher_id") or 0))
    if voucher is None:
        return False
    if voucher.plan_type.value != "FREE_TRIAL":
        return False
    if voucher.status.value == "EXPIRED" or voucher.deactivated_at is not None:
        return True
    if voucher.trial_expires_at is not None and utcnow() >= voucher.trial_expires_at:
        return True
    return False
