"""Public plan catalogue, mounted at `/api/v1/public/plans`.

No authentication: the captive portal lists the plans a customer can buy.
Only active plans are ever exposed here. A FREE_TRIAL plan disappears for the
rest of the local calendar day once its (plan, branch) bucket reached
`trial_daily_cap` - the same rule the claim endpoint enforces, resetting at
midnight in APP_TIMEZONE.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict

from app.branches.domain.repositories.branch_repository import BranchRepository
from app.branches.presentation.http.branch_router import get_branch_repository
from app.core.config import get_settings
from app.dashboard.domain.value_objects.dashboard_metrics import local_day_window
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
    upload_speed_mbps: float
    download_speed_mbps: float
    max_devices: int
    plan_type: str
    idle_timeout_minutes: int | None
    data_limit_gb: float | None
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
    branch_slug: str | None = Query(default=None, max_length=64),
    portal_key: str | None = Query(default=None, max_length=64),
    branches: BranchRepository = Depends(get_branch_repository),
    handler: ListPlansHandler = Depends(get_list_plans_handler),
    vouchers: VoucherRepository = Depends(get_voucher_repository),
) -> PublicPlanListResponse:
    if branch_slug is not None or portal_key is not None:
        branch = branches.get_by_portal(
            branch_slug=branch_slug or "", portal_key=portal_key or ""
        )
        if branch is None or not branch.is_active:
            raise HTTPException(status_code=404, detail="Branch portal not found.")
        branch_id = int(branch.id or 0)
    result = handler.handle(
        ListPlansQuery(
            page=page,
            page_size=page_size,
            active_only=True,
            branch_id=branch_id,
        )
    )
    # A FREE_TRIAL plan is invisible to customers for the rest of the local
    # calendar day once its (plan, branch) bucket hit `trial_daily_cap`. The
    # claim endpoint enforces the same bucket with the same window - hiding is
    # convenience, the 429 is the guarantee.
    window = local_day_window(get_settings().app_timezone, days=1)
    trial_ids = [
        item.id
        for item in result.items
        if str(item.plan_type).upper() == "FREE_TRIAL"
    ]
    claims_by_bucket = vouchers.trial_claims_by_plan(
        plan_ids=trial_ids, start=window.start_utc, end=window.end_utc
    )
    hide_trial = _trial_available_to_customer(request, vouchers)
    items: list[PublicPlanResponse] = []
    filtered = False
    for item in result.items:
        if str(item.plan_type).upper() == "FREE_TRIAL":
            if hide_trial or _trial_cap_reached(item, claims_by_bucket):
                filtered = True
                continue
        items.append(PublicPlanResponse.model_validate(item))
    return PublicPlanListResponse(
        items=items,
        total=len(items) if filtered else result.total,
        page=result.page,
        page_size=result.page_size,
    )


def _trial_cap_reached(plan, claims_by_bucket: dict[tuple[int, int], int]) -> bool:
    """Today's claims for this plan's bucket already reached its daily cap."""
    cap = int(getattr(plan, "trial_daily_cap", 0) or 0)
    if cap <= 0:
        return False
    bucket = (int(plan.id), int(plan.branch_id))
    return claims_by_bucket.get(bucket, 0) >= cap


def _trial_available_to_customer(
    request: Request, vouchers: VoucherRepository
) -> bool:
    """An expired/deactivated trial identity only sees paid packages."""
    session = verify_customer_token(request.cookies.get(CUSTOMER_SESSION_COOKIE))
    if session is None:
        return False
    voucher = vouchers.get_by_id(int(session.get("voucher_id") or 0))
    if voucher is None:
        # The voucher row may have been removed by expired-voucher retention;
        # the never-purged trial_claims ledger still proves this device already
        # had a free trial in the branch, so trials stay hidden.
        branch_id = int(session.get("branch_id") or 0)
        mac = str(session.get("mac") or "")
        claim_check = getattr(vouchers, "has_branch_trial_claim", None)
        if branch_id > 0 and mac and callable(claim_check):
            return bool(
                claim_check(branch_id=branch_id, mac_address=mac)
            )
        return False
    if voucher.plan_type.value != "FREE_TRIAL":
        return False
    if voucher.status.value == "EXPIRED" or voucher.deactivated_at is not None:
        return True
    if voucher.trial_expires_at is not None and utcnow() >= voucher.trial_expires_at:
        return True
    return False
