"""Admin Dashboard HTTP layer, mounted at `/api/v1/dashboard`.

    GET /dashboard/summary              cached 60s, six card values
    GET /dashboard/revenue-trend        ?range=7D|30D
    GET /dashboard/live-sessions        connected/browsing/idle/no-login
    GET /dashboard/recent-transactions  last 10 successful payments
    GET /dashboard/branch-quick-view    top 10 branches by today's revenue

The router is the composition root: it wires the SQL aggregation repository,
the Redis cache, and the Sessions context's live snapshot provider.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.core.config import get_settings
from app.dashboard.application.cache import (
    read_live_sessions,
    write_live_sessions,
)
from app.dashboard.application.dto import LiveSessionsBreakdownDTO
from app.dashboard.application.queries.get_branch_quick_view import (
    GetBranchQuickViewHandler,
)
from app.dashboard.application.queries.get_dashboard_summary import (
    GetDashboardSummaryHandler,
)
from app.dashboard.application.queries.get_recent_transactions import (
    GetRecentTransactionsHandler,
)
from app.dashboard.application.queries.get_revenue_trend import (
    GetRevenueTrendHandler,
)
from app.dashboard.domain.repositories.dashboard_repository import (
    DashboardRepository,
)
from app.dashboard.domain.value_objects.dashboard_metrics import SessionMetrics
from app.dashboard.infrastructure.persistence.sqlalchemy.dashboard_repo import (
    SqlAlchemyDashboardRepository,
)
from app.sessions.domain.entities.live_session import (
    ACTIVE,
    BYPASSED,
    CONNECTED,
    IDLE,
)
from app.sessions.domain.services.session_service import SessionService
from app.sessions.presentation.http.session_router import get_session_service
from app.shared.persistence.dependencies import get_db
from app.vouchers.application.queries.get_voucher_sales_metrics import (
    GetVoucherSalesMetricsHandler,
)
from app.vouchers.infrastructure.persistence.sqlalchemy.voucher_transaction_repo import (
    SqlAlchemyVoucherTransactionRepository,
)

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


# ------------------------------------------------------------ composition ---
def get_dashboard_repository(
    session: Session = Depends(get_db),
) -> DashboardRepository:
    return SqlAlchemyDashboardRepository(session)


def get_voucher_revenue(
    session: Session = Depends(get_db),
) -> Callable[[datetime, datetime], int]:
    """Voucher money for the Revenue Today card, sourced from Finance's table."""
    handler = GetVoucherSalesMetricsHandler(
        SqlAlchemyVoucherTransactionRepository(session)
    )

    def load(start: datetime, end: datetime) -> int:
        return handler.handle(start=start, end=end).revenue_minor

    return load


def get_live_session_metrics(
    session_service: SessionService = Depends(get_session_service),
) -> Callable[[], SessionMetrics]:
    """One snapshot provider reused by summary, live list and branch table."""

    def load() -> SessionMetrics:
        cached = read_live_sessions()
        if cached is not None:
            return cached

        overview = session_service.list()
        users_by_branch: dict[int, int] = {}
        for session in overview.sessions:
            if session.branch_id is None:
                continue
            if session.state in {ACTIVE, IDLE, CONNECTED, BYPASSED}:
                users_by_branch[session.branch_id] = (
                    users_by_branch.get(session.branch_id, 0) + 1
                )
        summary = overview.summary
        metrics = SessionMetrics(
            active_browsing=summary.active,
            idle_paid=summary.idle,
            no_login=summary.no_login,
            bypassed=summary.bypassed,
            total_connected=summary.total_online,
            users_by_branch=users_by_branch,
        )
        write_live_sessions(metrics)
        return metrics

    return load


def get_summary_handler(
    repository: DashboardRepository = Depends(get_dashboard_repository),
    live_sessions: Callable[[], SessionMetrics] = Depends(
        get_live_session_metrics
    ),
    voucher_revenue: Callable[[datetime, datetime], int] = Depends(
        get_voucher_revenue
    ),
) -> GetDashboardSummaryHandler:
    return GetDashboardSummaryHandler(
        repository=repository,
        live_sessions=live_sessions,
        timezone=get_settings().app_timezone,
        voucher_revenue=voucher_revenue,
    )


def get_trend_handler(
    repository: DashboardRepository = Depends(get_dashboard_repository),
) -> GetRevenueTrendHandler:
    return GetRevenueTrendHandler(
        repository=repository, timezone=get_settings().app_timezone
    )


def get_recent_handler(
    repository: DashboardRepository = Depends(get_dashboard_repository),
) -> GetRecentTransactionsHandler:
    return GetRecentTransactionsHandler(
        repository=repository, timezone=get_settings().app_timezone
    )


def get_branch_handler(
    repository: DashboardRepository = Depends(get_dashboard_repository),
    live_sessions: Callable[[], SessionMetrics] = Depends(
        get_live_session_metrics
    ),
) -> GetBranchQuickViewHandler:
    return GetBranchQuickViewHandler(
        repository=repository,
        live_sessions=live_sessions,
        timezone=get_settings().app_timezone,
    )


# ---------------------------------------------------------------- schemas ---
class DashboardSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    revenue_today: float
    active_sessions: int
    new_users_today: int
    devices_online: str
    warning_alerts: int
    critical_alerts: int
    capacity: str
    free_trial_claims: int
    free_trial_daily_cap: int
    banner_alert: str
    generated_at: str


class RevenueTrendPointResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    date: str
    amount: float
    transactions: int


class RevenueTrendResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    range: str
    points: list[RevenueTrendPointResponse]


class LiveSessionsBreakdownResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    active_browsing: int
    idle_paid: int
    no_login: int
    bypassed: int
    total_connected: int


class RecentTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    time: str
    occurred_at: str
    user: str
    plan_name: str | None
    branch_name: str | None
    source: str
    amount: float


class BranchQuickViewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    branch_id: int
    branch_name: str
    device_ip: str | None
    users_now: int
    device_status: str
    radius_status: str
    revenue_today: float
    alerts_count: int


# ----------------------------------------------------------------- routes ---
@router.get(
    "/summary",
    response_model=DashboardSummaryResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Cached dashboard cards",
)
def dashboard_summary(
    handler: GetDashboardSummaryHandler = Depends(get_summary_handler),
) -> DashboardSummaryResponse:
    return DashboardSummaryResponse.model_validate(handler.handle())


@router.get(
    "/revenue-trend",
    response_model=RevenueTrendResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Revenue grouped by local day (7D / 30D)",
)
def revenue_trend(
    range_: str = Query(
        default="7D",
        alias="range",
        pattern="^(7D|30D|7d|30d)$",
        description="7D or 30D",
    ),
    handler: GetRevenueTrendHandler = Depends(get_trend_handler),
) -> RevenueTrendResponse:
    return RevenueTrendResponse.model_validate(handler.handle(range_))


@router.get(
    "/live-sessions",
    response_model=LiveSessionsBreakdownResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Live session breakdown",
)
def live_sessions(
    load: Callable[[], SessionMetrics] = Depends(get_live_session_metrics),
) -> LiveSessionsBreakdownResponse:
    metrics = load()
    return LiveSessionsBreakdownResponse.model_validate(
        LiveSessionsBreakdownDTO(
            active_browsing=metrics.active_browsing,
            idle_paid=metrics.idle_paid,
            no_login=metrics.no_login,
            bypassed=metrics.bypassed,
            total_connected=metrics.total_connected,
        )
    )


@router.get(
    "/recent-transactions",
    response_model=list[RecentTransactionResponse],
    dependencies=[Depends(get_current_admin)],
    summary="Last 10 successful transactions",
)
def recent_transactions(
    limit: int = Query(default=10, ge=1, le=50),
    handler: GetRecentTransactionsHandler = Depends(get_recent_handler),
) -> list[RecentTransactionResponse]:
    return [
        RecentTransactionResponse.model_validate(item)
        for item in handler.handle(limit)
    ]


@router.get(
    "/branch-quick-view",
    response_model=list[BranchQuickViewResponse],
    dependencies=[Depends(get_current_admin)],
    summary="Top 10 branches by today's revenue",
)
def branch_quick_view(
    handler: GetBranchQuickViewHandler = Depends(get_branch_handler),
) -> list[BranchQuickViewResponse]:
    return [
        BranchQuickViewResponse.model_validate(item)
        for item in handler.handle(10)
    ]
