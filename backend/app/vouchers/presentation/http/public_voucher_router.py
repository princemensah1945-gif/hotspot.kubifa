"""Public voucher routes, mounted at `/api/v1/public`.

    POST /api/v1/public/purchase
    POST /api/v1/public/webhook/payment
    POST /api/v1/public/redeem

Purchase and redeem are IP rate-limited. The webhook is authenticated by the
provider signature instead (and is server-to-server, so CORS is irrelevant).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from app.admin.controller import get_rate_limiter
from app.branches.domain.repositories.branch_repository import BranchRepository
from app.branches.presentation.http.branch_router import get_branch_repository
from app.core.config import get_settings
from app.finance.application.commands.process_webhook import (
    ProcessWebhook,
    ProcessWebhookResult,
)
from app.finance.application.commands.record_pending_transaction import (
    RecordPendingTransactionCommand,
    RecordPendingTransactionHandler,
)
from app.finance.infrastructure.payment.express_pay_gateway import (
    ExpressPayFinanceGateway,
)
from app.finance.infrastructure.persistence.sqlalchemy.transaction_repo import (
    SqlAlchemyTransactionRepository,
)
from app.plans.domain.exceptions import PlanInactive, PlanNotFound
from app.plans.domain.repositories.plan_repository import PlanRepository
from app.plans.presentation.http.plan_router import get_plan_repository
from app.shared.persistence.dependencies import get_db
from app.shared.rate_limiter import (
    RateLimiter,
    RateLimitExceeded,
    RateLimitPolicy,
    public_purchase_ip_key,
    public_redeem_ip_key,
)
from app.vouchers.application.commands.generate_sale_voucher import (
    GenerateSaleVoucherHandler,
)
from app.vouchers.application.commands.redeem_voucher import (
    RedeemVoucherCommand,
    RedeemVoucherHandler,
)
from app.vouchers.application.handlers.payment_succeeded import (
    build_payment_succeeded_publisher,
)
from app.vouchers.application.voucher_activity import (
    failure_reason,
    record_attempt,
)
from app.vouchers.domain.entities.voucher import VoucherStatus
from app.vouchers.domain.entities.voucher_transaction import (
    CHANNEL_MANUAL,
    RESULT_ALREADY_ACTIVE,
    RESULT_FAILED,
    RESULT_SUCCESS,
)
from app.vouchers.domain.exceptions import VoucherCodeInvalid, VoucherError, VouchersSoldOut
from app.vouchers.domain.repositories.voucher_repository import VoucherRepository
from app.vouchers.domain.repositories.voucher_transaction_repository import (
    VoucherTransactionRepository,
)
from app.vouchers.domain.services.redemption_service import RedemptionService
from app.vouchers.domain.value_objects.mac_address import MacAddress
from app.vouchers.domain.value_objects.voucher_code import VoucherCode
from app.vouchers.infrastructure.network.coa_sender import PyradCoaSender
from app.vouchers.infrastructure.network.radius_provisioner import (
    SqlRadiusProvisioner,
)
from app.vouchers.infrastructure.payment.express_pay_gateway import (
    ExpressPayGateway,
)
from app.vouchers.infrastructure.persistence.sqlalchemy.voucher_transaction_repo import (
    SqlAlchemyVoucherTransactionRepository,
)
from app.vouchers.infrastructure.sms.sms_gateway import build_sms_gateway
from app.vouchers.presentation.http.voucher_router import get_voucher_repository

router = APIRouter(prefix="/public", tags=["public-vouchers"])


# ------------------------------------------------------------ composition ---
def get_radius_provisioner(
    session=Depends(get_db),
) -> SqlRadiusProvisioner:
    return SqlRadiusProvisioner(session)


def get_voucher_transaction_repository(
    session=Depends(get_db),
) -> VoucherTransactionRepository:
    return SqlAlchemyVoucherTransactionRepository(session)


def get_coa_sender() -> PyradCoaSender:
    return PyradCoaSender()


def get_redemption_service(
    repository: VoucherRepository = Depends(get_voucher_repository),
    provisioner: SqlRadiusProvisioner = Depends(get_radius_provisioner),
    coa_sender: PyradCoaSender = Depends(get_coa_sender),
    branches: BranchRepository = Depends(get_branch_repository),
) -> RedemptionService:
    settings = get_settings()
    return RedemptionService(
        repository,
        provisioner,
        coa_sender=coa_sender,
        branches=branches,
        lock_ttl_seconds=settings.voucher_lock_ttl_seconds,
    )


def get_payment_gateway() -> ExpressPayGateway:
    return ExpressPayGateway()


def get_sms_gateway():
    return build_sms_gateway()


def get_record_pending_handler(
    session=Depends(get_db),
) -> RecordPendingTransactionHandler:
    return RecordPendingTransactionHandler(SqlAlchemyTransactionRepository(session))


def get_process_webhook_handler(
    session=Depends(get_db),
) -> ProcessWebhook:
    return ProcessWebhook(
        gateway=ExpressPayFinanceGateway(),
        repository=SqlAlchemyTransactionRepository(session),
        publisher=build_payment_succeeded_publisher(session),
    )


def get_redeem_handler(
    redemption: RedemptionService = Depends(get_redemption_service),
) -> RedeemVoucherHandler:
    return RedeemVoucherHandler(redemption)


# ------------------------------------------------------------ rate limits ---
def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _enforce(
    request: Request,
    limiter: RateLimiter,
    *,
    key_factory: Callable[[str], str],
    limit: int,
    cooldown_seconds: int | None = None,
) -> None:
    settings = get_settings()
    if not settings.public_rate_limit_enabled:
        return
    result = limiter.consume(
        [key_factory(_client_ip(request))],
        policy=RateLimitPolicy(
            limit=limit, window_seconds=settings.public_rate_limit_window_seconds
        ),
    )
    if not result.allowed:
        raise RateLimitExceeded(
            retry_after=result.retry_after,
            message="Too many requests. Please try again shortly.",
            cooldown_seconds=cooldown_seconds,
        )


def enforce_purchase_rate_limit(
    request: Request, limiter: RateLimiter = Depends(get_rate_limiter)
) -> None:
    _enforce(
        request,
        limiter,
        key_factory=public_purchase_ip_key,
        limit=get_settings().public_purchase_rate_limit_attempts,
    )


def enforce_redeem_rate_limit(
    request: Request, limiter: RateLimiter = Depends(get_rate_limiter)
) -> None:
    settings = get_settings()
    _enforce(
        request,
        limiter,
        key_factory=public_redeem_ip_key,
        limit=settings.public_redeem_rate_limit_attempts,
        # The portal disables Activate for this long after a 429; the window
        # above only decides when the server accepts a slot again.
        cooldown_seconds=settings.public_redeem_cooldown_seconds,
    )


# ------------------------------------------------------------- contracts ---
class PurchaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    plan_id: int = Field(gt=0)
    mac_address: str = Field(min_length=1, max_length=32)
    phone: str | None = Field(
        default=None,
        max_length=32,
        description="Optional; used only for the SMS backup copy of the voucher.",
    )


class PurchaseResponse(BaseModel):
    checkout_url: str
    reference: str


class RedeemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    voucher_code: str = Field(min_length=1, max_length=64)
    mac_address: str = Field(min_length=1, max_length=32)


class RedeemResponse(BaseModel):
    voucher_code: str
    plan_id: int
    status: str
    expires_at: datetime | None
    message: str = "Voucher activated. You are now online."


class WebhookResponse(BaseModel):
    status: str


# --------------------------------------------------------------- routes ---
@router.post(
    "/purchase",
    response_model=PurchaseResponse,
    dependencies=[Depends(enforce_purchase_rate_limit)],
    summary="Start an ExpressPay checkout for a plan",
)
def purchase(
    payload: PurchaseRequest,
    plans: PlanRepository = Depends(get_plan_repository),
    vouchers: VoucherRepository = Depends(get_voucher_repository),
    payment: ExpressPayGateway = Depends(get_payment_gateway),
    ledger: RecordPendingTransactionHandler = Depends(get_record_pending_handler),
) -> PurchaseResponse:
    mac = MacAddress(payload.mac_address)  # 400 when malformed

    plan = plans.get(payload.plan_id)
    if plan is None:
        raise PlanNotFound("The selected plan is not available.")
    if not plan.is_active:
        raise PlanInactive()
    if plan.id is None:  # pragma: no cover
        raise PlanNotFound()

    # A plan does not need a pre-generated batch to be sold: mint one voucher
    # on the first sale (an "Online sale - <date>" batch) so empty stock can
    # never block the checkout. It stays UNUSED until the payment succeeds.
    GenerateSaleVoucherHandler(plans=plans, vouchers=vouchers).ensure_stock(
        plan.id
    )
    if vouchers.count_available(plan.id) < 1:
        # Minting failed (Redis/DB hiccup); still never take money for nothing.
        raise VouchersSoldOut()

    reference = f"KOJO-{uuid4().hex[:16].upper()}"
    session = payment.create_checkout(
        plan_id=plan.id,
        plan_name=plan.name,
        price_minor=plan.price_minor,
        currency=plan.currency,
        mac_address=mac.value,
        phone=payload.phone,
        reference=reference,
    )
    # Finance owns the ledger; checkout failures never create a row.
    ledger.handle(
        RecordPendingTransactionCommand(
            express_pay_ref=session.reference,
            amount_minor=plan.price_minor,
            mac_address=mac.value,
            plan_id=plan.id,
            phone=payload.phone,
            express_pay_token=session.token,
        )
    )
    return PurchaseResponse(
        checkout_url=session.checkout_url, reference=session.reference
    )


async def _read_raw_body(request: Request) -> bytes:
    """Raw bytes are required for HMAC verification (parsed JSON is not)."""
    return await request.body()


@router.post(
    "/webhook/payment",
    response_model=WebhookResponse,
    summary="ExpressPay payment webhook",
    include_in_schema=True,
)
def payment_webhook(
    request: Request,
    raw_body: bytes = Depends(_read_raw_body),
    handler: ProcessPaymentWebhook = Depends(get_process_webhook_handler),
) -> WebhookResponse:
    result: ProcessWebhookResult = handler.execute(
        raw_body=raw_body, headers=dict(request.headers)
    )
    return WebhookResponse(status=result.status)


@router.post(
    "/redeem",
    response_model=RedeemResponse,
    dependencies=[Depends(enforce_redeem_rate_limit)],
    summary="Redeem a voucher code and provision the customer's MAC",
)
def redeem(
    payload: RedeemRequest,
    handler: RedeemVoucherHandler = Depends(get_redeem_handler),
    vouchers: VoucherRepository = Depends(get_voucher_repository),
    plans: PlanRepository = Depends(get_plan_repository),
    activity: VoucherTransactionRepository = Depends(
        get_voucher_transaction_repository
    ),
) -> RedeemResponse:
    # Canonical form matches what the table stores; a malformed code is kept
    # as typed so the failed attempt is still visible on the Finance page.
    try:
        canonical = VoucherCode(payload.voucher_code).value
    except VoucherCodeInvalid:
        canonical = payload.voucher_code

    prior = vouchers.get_by_code(canonical) if canonical else None
    plan = plans.get(prior.plan_id) if prior is not None else None

    try:
        voucher = handler.handle(
            RedeemVoucherCommand(
                voucher_code=payload.voucher_code,
                mac_address=payload.mac_address,
            )
        )
    except VoucherError as error:
        recorded = record_attempt(
            activity,
            code=canonical,
            channel=CHANNEL_MANUAL,
            result=RESULT_FAILED,
            mac_address=payload.mac_address,
            voucher_id=prior.id if prior is not None else None,
            branch_id=prior.branch_id if prior is not None else None,
            plan_id=prior.plan_id if prior is not None else None,
            plan=plan,
            failure_reason=failure_reason(error),
        )
        if recorded is not None:
            # The 4xx rolls the request transaction back; keep the audit row.
            activity.commit()
        raise

    # Re-entering a code this device already holds is not a new sale.
    already_active = prior is not None and prior.status is VoucherStatus.USED
    record_attempt(
        activity,
        code=voucher.code,
        channel=CHANNEL_MANUAL,
        result=RESULT_ALREADY_ACTIVE if already_active else RESULT_SUCCESS,
        mac_address=payload.mac_address,
        voucher_id=voucher.id,
        branch_id=voucher.branch_id,
        plan_id=voucher.plan_id,
        plan=plan,
    )
    return RedeemResponse(
        voucher_code=voucher.formatted_code,
        plan_id=voucher.plan_id,
        status=voucher.status,
        expires_at=voucher.expires_at,
    )
