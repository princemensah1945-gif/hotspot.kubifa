"""Admin Finance routes, mounted at `/api/v1/finance`.

    GET /api/v1/finance/metrics
    GET /api/v1/finance/transactions
    GET /api/v1/finance/transactions/{transaction_id}

The ledger is read-only over HTTP: rows are created by checkout and advanced by
the webhook (or the reconciliation task).
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.branches.domain.repositories.branch_repository import BranchRepository
from app.branches.presentation.http.branch_router import get_branch_repository
from app.core.config import get_settings
from app.finance.application.dto import (
    FinanceMetricsDTO,
    TransactionDTO,
    TransactionPage,
    minor_to_ghs,
)
from app.finance.application.queries.get_finance_metrics import (
    GetFinanceMetricsHandler,
)
from app.finance.application.queries.list_transactions import (
    ListTransactionsHandler,
    ListTransactionsQuery,
)
from app.finance.application.windows import finance_windows
from app.finance.domain.entities.transaction import TransactionStatus
from app.finance.domain.exceptions import TransactionNotFound
from app.finance.domain.repositories.transaction_repository import (
    TransactionRepository,
)
from app.finance.infrastructure.persistence.sqlalchemy.transaction_repo import (
    SqlAlchemyTransactionRepository,
)
from app.plans.domain.entities.plan import Plan
from app.plans.domain.repositories.plan_repository import PlanRepository
from app.plans.presentation.http.plan_router import get_plan_repository
from app.shared.clock import utcnow
from app.shared.persistence.dependencies import get_db
from app.vouchers.application.queries.get_voucher_sales_metrics import (
    GetVoucherSalesMetricsHandler,
)
from app.vouchers.domain.repositories.voucher_transaction_repository import (
    VoucherTransactionRepository,
)
from app.vouchers.infrastructure.persistence.sqlalchemy.voucher_transaction_repo import (
    SqlAlchemyVoucherTransactionRepository,
)

router = APIRouter(
    prefix="/finance",
    tags=["finance"],
    dependencies=[Depends(get_current_admin)],
)

StatusFilter = Literal["PENDING", "SUCCESS", "FAILED"]
PeriodName = Literal["today", "week", "month", "custom"]
VoucherResult = Literal["SUCCESS", "FAILED", "ALREADY_ACTIVE", "SWITCHED"]
VoucherChannel = Literal["ONLINE", "MANUAL"]
LedgerStatus = Literal[
    "PENDING", "SUCCESS", "FAILED", "ALREADY_ACTIVE", "SWITCHED"
]


# ------------------------------------------------------------ composition ---
def get_transaction_repository(
    session: Session = Depends(get_db),
) -> TransactionRepository:
    return SqlAlchemyTransactionRepository(session)


def get_list_handler(
    repository: TransactionRepository = Depends(get_transaction_repository),
) -> ListTransactionsHandler:
    return ListTransactionsHandler(repository)


def get_voucher_activity_repository(
    session: Session = Depends(get_db),
) -> VoucherTransactionRepository:
    return SqlAlchemyVoucherTransactionRepository(session)


def get_voucher_sales_handler(
    repository: VoucherTransactionRepository = Depends(
        get_voucher_activity_repository
    ),
) -> GetVoucherSalesMetricsHandler:
    return GetVoucherSalesMetricsHandler(repository)


def get_metrics_handler(
    repository: TransactionRepository = Depends(get_transaction_repository),
    voucher_sales: GetVoucherSalesMetricsHandler = Depends(
        get_voucher_sales_handler
    ),
) -> GetFinanceMetricsHandler:
    return GetFinanceMetricsHandler(
        repository,
        timezone=get_settings().app_timezone,
        # The voucher context owns its own totals; Finance only sums them.
        voucher_sales=lambda start, end: asdict(
            voucher_sales.handle(start=start, end=end)
        ),
    )


# ------------------------------------------------------------- contracts ---
class FinanceMetricsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    period: str
    period_start: str
    period_end: str
    revenue_period_ghs: str
    revenue_period_momo_ghs: str
    revenue_period_voucher_ghs: str
    revenue_week_ghs: str
    revenue_week_momo_ghs: str
    revenue_week_voucher_ghs: str
    revenue_month_ghs: str
    revenue_month_momo_ghs: str
    revenue_month_voucher_ghs: str
    failed_count: int
    failed_amount_ghs: str
    transactions_period: int
    revenue_today_ghs: str
    revenue_today_voucher_ghs: str
    transactions_today: int
    average_order_value_ghs: str


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    express_pay_ref: str
    amount_minor: int
    amount_ghs: str
    currency: str
    status: str
    mac_address: str | None
    plan_id: int | None
    phone: str | None
    paid_at: datetime | None
    created_at: datetime | None
    updated_at: datetime | None
    fulfillment_status: str
    voucher_id: int | None = None
    fulfilled_at: datetime | None = None
    fulfillment_attempts: int = 0
    last_fulfillment_error: str | None = None


class TransactionListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[TransactionResponse]
    total: int
    page: int
    page_size: int


class VoucherTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    code: str
    plan_id: int | None
    plan_name: str | None
    mac_address: str | None
    amount_minor: int
    amount_ghs: str
    currency: str
    channel: str
    result: str
    failure_reason: str | None
    payment_ref: str | None


class VoucherTransactionListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[VoucherTransactionResponse]
    total: int
    page: int
    page_size: int


class LedgerEntryResponse(BaseModel):
    """One row of the global ledger, whichever table it came from."""

    id: str
    source: Literal["EXPRESSPAY", "VOUCHER"]
    reference: str
    amount_minor: int
    amount_ghs: str
    currency: str
    status: str
    plan_id: int | None
    plan_name: str | None
    branch_id: int | None = None
    branch_name: str | None = None
    mac_address: str | None
    phone: str | None = None
    channel: str | None = None
    failure_reason: str | None = None
    occurred_at: datetime
    paid_at: datetime | None = None


class LedgerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[LedgerEntryResponse]
    total: int
    page: int
    page_size: int


def _ledger_entry_matches(
    entry: LedgerEntryResponse,
    *,
    term: str,
    compact: str,
    digits: str,
) -> bool:
    raw = term.lower()
    fields = (
        entry.reference,
        entry.mac_address,
        entry.plan_name,
        entry.branch_name,
        entry.phone,
    )
    for value in fields:
        text = str(value or "")
        if text and raw in text.lower():
            return True
        if text and compact:
            normalised = "".join(
                ch for ch in text.upper() if ch.isalnum()
            )
            if compact in normalised:
                return True
    if len(digits) >= 7:
        tail = digits[-9:]
        for value in (entry.phone, entry.mac_address):
            value_digits = "".join(ch for ch in str(value or "") if ch.isdigit())
            if value_digits and tail in value_digits:
                return True
    return False


# --------------------------------------------------------------- routes ---
@router.get(
    "/metrics",
    response_model=FinanceMetricsResponse,
    summary="Revenue and volume metrics for the admin dashboard",
)
def get_metrics(
    period: PeriodName = Query(default="today"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    handler: GetFinanceMetricsHandler = Depends(get_metrics_handler),
) -> FinanceMetricsResponse:
    dto: FinanceMetricsDTO = handler.handle(
        period=period,
        start_date=start_date,
        end_date=end_date,
        now=utcnow(),
    )
    return FinanceMetricsResponse.model_validate(dto)


@router.get(
    "/ledger",
    response_model=LedgerResponse,
    summary="Global ledger: MoMo payments and voucher activity in one list",
)
def list_ledger(
    period: PeriodName = Query(default="today"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    status_filter: LedgerStatus | None = Query(default=None, alias="status"),
    plan_id: int | None = Query(default=None, ge=1),
    search: str | None = Query(default=None, max_length=128),
    q: str | None = Query(default=None, max_length=128),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    transactions: TransactionRepository = Depends(get_transaction_repository),
    vouchers: VoucherTransactionRepository = Depends(
        get_voucher_activity_repository
    ),
    plans: PlanRepository = Depends(get_plan_repository),
    branch_repository: BranchRepository = Depends(get_branch_repository),
) -> LedgerResponse:
    window, _, _ = finance_windows(
        get_settings().app_timezone,
        period=period,
        start_date=start_date,
        end_date=end_date,
    )

    tx_status = (
        TransactionStatus(status_filter)
        if status_filter in {"PENDING", "SUCCESS", "FAILED"}
        else None
    )
    voucher_result = (
        status_filter
        if status_filter in {"SUCCESS", "FAILED", "ALREADY_ACTIVE", "SWITCHED"}
        else None
    )

    plan_cache: dict[int, Plan | None] = {}
    names: dict[int, str] = {}
    branches: dict[int, str] = {}

    def plan_of(value: int | None) -> Plan | None:
        if value is None:
            return None
        if value not in plan_cache:
            plan_cache[value] = plans.get(value)
        return plan_cache[value]

    def plan_name(value: int | None) -> str | None:
        if value is None:
            return None
        if value not in names:
            plan = plan_of(value)
            names[value] = plan.name if plan is not None else f"Plan #{value}"
        return names[value]

    def branch_name(value: int | None) -> str | None:
        plan = plan_of(value)
        if plan is None or plan.branch_id is None:
            return None
        if plan.branch_id not in branches:
            branch = branch_repository.get(plan.branch_id)
            branches[plan.branch_id] = (
                branch.name if branch is not None else f"Branch #{plan.branch_id}"
            )
        return branches[plan.branch_id]

    entries: list[LedgerEntryResponse] = []

    if status_filter != "ALREADY_ACTIVE":
        tx_items, _ = transactions.list(
            start_date=window.start,
            end_date=window.end,
            status=tx_status,
            plan_id=plan_id,
            offset=0,
            limit=1000,
        )
        for item in tx_items:
            entries.append(
                LedgerEntryResponse(
                    id=f"tx-{item.id}",
                    source="EXPRESSPAY",
                    reference=item.express_pay_ref,
                    amount_minor=item.amount.amount_minor,
                    amount_ghs=minor_to_ghs(item.amount.amount_minor),
                    currency=item.amount.currency,
                    status=item.status.value,
                    plan_id=item.plan_id,
                    plan_name=plan_name(item.plan_id),
                    branch_name=branch_name(item.plan_id),
                    mac_address=item.mac_address,
                    phone=item.phone,
                    occurred_at=item.paid_at or item.created_at or window.start,
                    paid_at=item.paid_at,
                )
            )

    if status_filter != "PENDING":
        voucher_items, _ = vouchers.list(
            start=window.start,
            end=window.end,
            result=voucher_result,
            channel=None,
            plan_id=plan_id,
            offset=0,
            limit=1000,
        )
        for item in voucher_items:
            # A re-entry of a code that is already online is an audit event, not
            # money: it must not duplicate the original SUCCESS row in the
            # ledger. Ask for it explicitly (`?status=ALREADY_ACTIVE`) to see it.
            if item.result == "ALREADY_ACTIVE" and status_filter != "ALREADY_ACTIVE":
                continue
            entries.append(
                LedgerEntryResponse(
                    id=f"vc-{item.id}",
                    source="VOUCHER",
                    reference=item.code,
                    amount_minor=item.amount_minor,
                    amount_ghs=minor_to_ghs(item.amount_minor),
                    currency=item.currency,
                    status=item.result,
                    plan_id=item.plan_id,
                    plan_name=item.plan_name or plan_name(item.plan_id),
                    branch_name=branch_name(item.plan_id),
                    mac_address=item.mac_address,
                    channel=item.channel,
                    failure_reason=item.failure_reason,
                    occurred_at=item.occurred_at,
                )
            )

    term = (search or q or "").strip()
    if term:
        compact = "".join(ch for ch in term.upper() if ch.isalnum())
        digits = "".join(ch for ch in term if ch.isdigit())
        entries = [
            entry
            for entry in entries
            if _ledger_entry_matches(
                entry, term=term, compact=compact, digits=digits
            )
        ]

    entries.sort(key=lambda entry: entry.occurred_at, reverse=True)
    total = len(entries)
    start = (page - 1) * page_size
    return LedgerResponse(
        items=entries[start : start + page_size],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/transactions",
    response_model=TransactionListResponse,
    summary="List ledger transactions (read-only)",
)
def list_transactions(
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    status_filter: StatusFilter | None = Query(default=None, alias="status"),
    plan_id: int | None = Query(default=None, ge=1),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    handler: ListTransactionsHandler = Depends(get_list_handler),
) -> TransactionListResponse:
    page_result: TransactionPage = handler.handle(
        ListTransactionsQuery(
            start_date=start_date,
            end_date=end_date,
            status=TransactionStatus(status_filter) if status_filter else None,
            plan_id=plan_id,
            page=page,
            page_size=page_size,
        )
    )
    return TransactionListResponse.model_validate(page_result)


@router.get(
    "/voucher-transactions",
    response_model=VoucherTransactionListResponse,
    summary="List voucher redemption attempts (success and failure)",
)
def list_voucher_transactions(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    result: VoucherResult | None = Query(default=None),
    channel: VoucherChannel | None = Query(default=None),
    plan_id: int | None = Query(default=None, ge=1),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    repository: VoucherTransactionRepository = Depends(
        get_voucher_activity_repository
    ),
) -> VoucherTransactionListResponse:
    window, _, _ = finance_windows(
        get_settings().app_timezone,
        period="custom" if start_date is not None else "today",
        start_date=start_date,
        end_date=end_date,
    )
    items, total = repository.list(
        start=window.start,
        end=window.end,
        result=result,
        channel=channel,
        plan_id=plan_id,
        offset=(page - 1) * page_size,
        limit=page_size,
    )
    return VoucherTransactionListResponse(
        items=[
            VoucherTransactionResponse(
                id=item.id or 0,
                occurred_at=item.occurred_at,
                code=item.code,
                plan_id=item.plan_id,
                plan_name=item.plan_name,
                mac_address=item.mac_address,
                amount_minor=item.amount_minor,
                amount_ghs=minor_to_ghs(item.amount_minor),
                currency=item.currency,
                channel=item.channel,
                result=item.result,
                failure_reason=item.failure_reason,
                payment_ref=item.payment_ref,
            )
            for item in items
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/transactions/unfulfilled",
    response_model=TransactionListResponse,
    summary="SUCCESS transactions still awaiting voucher provisioning",
)
def list_unfulfilled_transactions(
    limit: int = Query(default=100, ge=1, le=500),
    repository: TransactionRepository = Depends(get_transaction_repository),
) -> TransactionListResponse:
    items = repository.unfulfilled_success(limit=limit)
    page_result = TransactionPage(
        items=[TransactionDTO.from_entity(item) for item in items],
        total=len(items),
        page=1,
        page_size=limit,
    )
    return TransactionListResponse.model_validate(page_result)


@router.get(
    "/transactions/{transaction_id}",
    response_model=TransactionResponse,
    summary="Fetch one ledger transaction",
)
def get_transaction(
    transaction_id: int,
    repository: TransactionRepository = Depends(get_transaction_repository),
) -> TransactionResponse:
    transaction = repository.get(transaction_id)
    if transaction is None:
        raise TransactionNotFound()
    return TransactionResponse.model_validate(TransactionDTO.from_entity(transaction))
