"""Public voucher routes, mounted at `/api/v1/public`.

    POST /api/v1/public/purchase
    POST /api/v1/public/webhook/payment
    POST /api/v1/public/redeem

Purchase and redeem are IP rate-limited. The webhook is authenticated by the
provider signature instead (and is server-to-server, so CORS is irrelevant).
"""

from __future__ import annotations

import logging
import re
import secrets
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.admin.controller import get_rate_limiter
from app.branches.domain.repositories.branch_repository import BranchRepository
from app.branches.domain.services.portal_identity import (
    branch_portal_path,
    is_valid_portal_key,
)
from app.branches.presentation.http.branch_router import get_branch_repository
from app.core.config import get_settings
from app.dashboard.domain.value_objects.dashboard_metrics import (
    local_day_window,
)
from app.devices.presentation.http.infrastructure_router import (
    get_adapter_factory,
    get_device_repository,
)
from app.finance.application.commands.process_webhook import (
    ProcessWebhook,
    ProcessWebhookResult,
    fulfill_transaction,
    validate_payment_verification,
)
from app.finance.application.events import PaymentSucceededPublisher
from app.finance.domain.entities.transaction import (
    FulfillmentStatus,
    Transaction,
    TransactionStatus,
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
from app.shared.customer_auth import (
    CUSTOMER_SESSION_COOKIE,
    customer_token_failure_reason,
    customer_token_is_read_only,
    issue_customer_token,
    issue_payment_return_token,
    issue_portal_context_token,
    issue_status_handoff_token,
    set_customer_session_cookie,
    verify_customer_token,
    verify_payment_return_token,
    verify_portal_context_token,
    voucher_session_duration_seconds,
    voucher_session_expiry,
    voucher_session_ttl_seconds,
)
from app.shared.clock import utcnow
from app.shared.persistence.dependencies import get_db
from app.shared.rate_limiter import (
    RateLimiter,
    RateLimiterUnavailable,
    RateLimitExceeded,
    RateLimitPolicy,
    public_purchase_ip_key,
    public_purchase_mac_key,
    public_purchase_phone_key,
    public_redeem_ip_key,
    public_redeem_mac_key,
    public_switch_ip_key,
    public_switch_voucher_key,
    resolve_client_ip,
)
from app.shared.redis import get_redis
from app.vouchers.application.commands.generate_sale_voucher import (
    GenerateSaleVoucherHandler,
)
from app.vouchers.application.commands.redeem_voucher import (
    RedeemVoucherCommand,
    RedeemVoucherHandler,
)
from app.vouchers.application.commands.switch_voucher_session import (
    SwitchVoucherSessionCommand,
    SwitchVoucherSessionHandler,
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
    CHANNEL_ONLINE,
    REASON_WRONG_BRANCH,
    RESULT_ALREADY_ACTIVE,
    RESULT_FAILED,
    RESULT_SUCCESS,
    RESULT_SWITCHED,
)
from app.vouchers.domain.exceptions import (
    NoVoucherAvailable,
    TrialAlreadyClaimed,
    TrialDailyCapReached,
    TrialPhoneNotVerified,
    TrialPhoneRequired,
    VoucherCodeInvalid,
    VoucherError,
    VoucherExpired,
    VoucherMacMismatch,
    VoucherNotFound,
    VoucherVoided,
    VouchersSoldOut,
)
from app.vouchers.domain.repositories.voucher_repository import VoucherRepository
from app.vouchers.domain.repositories.voucher_transaction_repository import (
    VoucherTransactionRepository,
)
from app.vouchers.domain.services.redemption_service import RedemptionService
from app.vouchers.domain.value_objects.mac_address import MacAddress
from app.vouchers.domain.value_objects.phone import normalise_phone_e164
from app.vouchers.domain.value_objects.switch_secret import (
    normalise_switch_secret,
)
from app.vouchers.domain.value_objects.voucher_code import VoucherCode
from app.vouchers.infrastructure.network.coa_verifier import RouterCoaVerifier
from app.vouchers.infrastructure.network.device_mac_verifier import RouterMacVerifier
from app.vouchers.infrastructure.network.router_login_url import (
    resolve_router_login_url,
)
from app.vouchers.infrastructure.network.routeros_binding import RouteroSTrialBinding
from app.vouchers.infrastructure.network.voucher_live_sessions import (
    VoucherLiveSessionReader,
)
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
logger = logging.getLogger(__name__)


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


def get_trial_verifier(
    devices=Depends(get_device_repository),
    adapters=Depends(get_adapter_factory),
) -> RouterMacVerifier:
    return RouterMacVerifier(devices=devices, adapter_factory=adapters)


def get_router_binding(
    devices=Depends(get_device_repository),
    adapters=Depends(get_adapter_factory),
) -> RouteroSTrialBinding:
    return RouteroSTrialBinding(devices=devices, adapter_factory=adapters)


def get_coa_verifier(
    devices=Depends(get_device_repository),
    adapters=Depends(get_adapter_factory),
) -> RouterCoaVerifier:
    return RouterCoaVerifier(devices=devices, adapter_factory=adapters)


def get_voucher_live_sessions(
    devices=Depends(get_device_repository),
    adapters=Depends(get_adapter_factory),
) -> VoucherLiveSessionReader:
    return VoucherLiveSessionReader(devices=devices, adapter_factory=adapters)


def get_redemption_service(
    repository: VoucherRepository = Depends(get_voucher_repository),
    provisioner: SqlRadiusProvisioner = Depends(get_radius_provisioner),
    coa_sender: PyradCoaSender = Depends(get_coa_sender),
    branches: BranchRepository = Depends(get_branch_repository),
    trial_verifier: RouterMacVerifier = Depends(get_trial_verifier),
    router_binding: RouteroSTrialBinding = Depends(get_router_binding),
    coa_verifier: RouterCoaVerifier = Depends(get_coa_verifier),
    live_sessions: VoucherLiveSessionReader = Depends(get_voucher_live_sessions),
) -> RedemptionService:
    settings = get_settings()
    return RedemptionService(
        repository,
        provisioner,
        coa_sender=coa_sender,
        coa_verifier=coa_verifier,
        branches=branches,
        trial_verifier=trial_verifier,
        router_binding=router_binding,
        live_sessions=live_sessions,
        lock_ttl_seconds=settings.voucher_lock_ttl_seconds,
        switch_cooldown_seconds=settings.voucher_switch_cooldown_seconds,
    )


def get_switch_voucher_handler(
    vouchers: VoucherRepository = Depends(get_voucher_repository),
    provisioner: SqlRadiusProvisioner = Depends(get_radius_provisioner),
    router_binding: RouteroSTrialBinding = Depends(get_router_binding),
    mac_verifier: RouterMacVerifier = Depends(get_trial_verifier),
    live_sessions: VoucherLiveSessionReader = Depends(get_voucher_live_sessions),
    coa_sender: PyradCoaSender = Depends(get_coa_sender),
    coa_verifier: RouterCoaVerifier = Depends(get_coa_verifier),
    devices=Depends(get_device_repository),
    adapters=Depends(get_adapter_factory),
    branches: BranchRepository = Depends(get_branch_repository),
) -> SwitchVoucherSessionHandler:
    settings = get_settings()
    return SwitchVoucherSessionHandler(
        vouchers=vouchers,
        provisioner=provisioner,
        router_binding=router_binding,
        mac_verifier=mac_verifier,
        live_sessions=live_sessions,
        coa_sender=coa_sender,
        coa_verifier=coa_verifier,
        devices=devices,
        adapter_factory=adapters,
        branches=branches,
        cooldown_seconds=settings.voucher_switch_cooldown_seconds,
        max_secret_attempts=settings.switch_secret_max_attempts,
        secret_lock_seconds=settings.switch_secret_lock_seconds,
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


def get_finance_transaction_repository(
    session=Depends(get_db),
) -> SqlAlchemyTransactionRepository:
    return SqlAlchemyTransactionRepository(session)


def get_finance_payment_gateway() -> ExpressPayFinanceGateway:
    return ExpressPayFinanceGateway()


def get_payment_succeeded_publisher(session=Depends(get_db)):
    return build_payment_succeeded_publisher(session)


def get_redeem_handler(
    redemption: RedemptionService = Depends(get_redemption_service),
) -> RedeemVoucherHandler:
    return RedeemVoucherHandler(redemption)


# ------------------------------------------------------------ rate limits ---
# One indistinguishable public error for every "the code cannot be used" state:
# not found (including purged vouchers), expired, void, bound to another device,
# or from another branch. Detailed reasons stay in voucher_transactions/logs.
_PUBLIC_INVALID_VOUCHER_MESSAGE = (
    "This voucher code is invalid or no longer available."
)
_GENERIC_REDEEM_ERRORS = (
    VoucherCodeInvalid,
    VoucherNotFound,
    VoucherExpired,
    VoucherVoided,
    VoucherMacMismatch,
)


def _public_invalid_voucher() -> VoucherCodeInvalid:
    return VoucherCodeInvalid(_PUBLIC_INVALID_VOUCHER_MESSAGE)


def _masked_code(code: str) -> str:
    cleaned = str(code or "")
    return f"***{cleaned[-4:]}" if len(cleaned) > 4 else "***"


def _client_ip(request: Request) -> str:
    settings = get_settings()
    peer = request.client.host if request.client else None
    return resolve_client_ip(peer, request.headers, settings.trusted_proxy_list)


def _consume_or_raise(
    limiter: RateLimiter,
    keys: list[str],
    *,
    limit: int,
    cooldown_seconds: int | None = None,
    fail_closed: bool = False,
) -> None:
    settings = get_settings()
    if not settings.public_rate_limit_enabled:
        return
    result = limiter.consume(
        keys,
        policy=RateLimitPolicy(
            limit=limit, window_seconds=settings.public_rate_limit_window_seconds
        ),
        fail_closed=fail_closed,
    )
    if fail_closed and getattr(result, "degraded", False):
        # Voucher redemption must never lose brute-force protection just
        # because Redis is down; fail closed with a retryable 503.
        raise RateLimiterUnavailable()
    if not result.allowed:
        raise RateLimitExceeded(
            retry_after=result.retry_after,
            message="Too many requests. Please try again shortly.",
            cooldown_seconds=cooldown_seconds,
        )


def _enforce(
    request: Request,
    limiter: RateLimiter,
    *,
    key_factory: Callable[[str], str],
    limit: int,
    cooldown_seconds: int | None = None,
    fail_closed: bool = False,
) -> None:
    _consume_or_raise(
        limiter,
        [key_factory(_client_ip(request))],
        limit=limit,
        cooldown_seconds=cooldown_seconds,
        fail_closed=fail_closed,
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
        # Voucher guessing protection must survive a Redis outage.
        fail_closed=True,
    )


def _resolve_router_id(devices, branch_id: int) -> int | None:
    """Pick the branch router a customer session token is bound to."""
    try:
        items, _ = devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
    except Exception:  # noqa: BLE001 - token can be issued without router binding
        return None
    if not items:
        return None
    active = [item for item in items if getattr(item, "status", None) == "ACTIVE"]
    chosen = (active or items)[0]
    return int(chosen.id) if getattr(chosen, "id", None) is not None else None


def _set_customer_session_cookie(
    response: Response, token: str, *, max_age: int | None = None
) -> None:
    set_customer_session_cookie(response, token, max_age=max_age)


def _issue_portal_session(
    *,
    response: Response,
    vouchers: VoucherRepository,
    voucher_id: int,
    mac: MacAddress,
    branch_id: int,
    router_id: int | None,
    request: Request | None,
) -> str:
    now = utcnow()
    handoff_token = vouchers.create_handoff_token(
        voucher_id=voucher_id,
        # The claimed-voucher dialog waits for the customer to save the code
        # before auto-connecting; the token is still single-use and bound to
        # the customer session cookie.
        expires_at=now + timedelta(minutes=10),
    )
    settings = get_settings()
    voucher = None
    getter = getattr(vouchers, "get", None) or getattr(
        vouchers, "get_by_id", None
    )
    if getter is not None:
        try:
            voucher = getter(voucher_id)
        except Exception:  # noqa: BLE001 - fallback TTL must not block sale
            voucher = None
    ttl = (
        voucher_session_ttl_seconds(
            voucher,
            now=now,
            fallback_seconds=settings.resolved_customer_cookie_ttl_seconds,
        )
        if voucher is not None
        else settings.resolved_customer_cookie_ttl_seconds
    )
    if ttl <= 0:
        ttl = settings.resolved_customer_cookie_ttl_seconds
    session_token = issue_customer_token(
        voucher_id=voucher_id,
        mac=str(mac),
        branch_id=branch_id,
        router_id=router_id,
        client_ip=_client_ip(request) if request is not None else None,
        ttl_seconds=ttl,
    )
    _set_customer_session_cookie(response, session_token, max_age=ttl)
    return handoff_token


# ------------------------------------------------------------- contracts ---
class PortalContextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    branch_slug: str | None = Field(default=None, max_length=64)
    portal_key: str | None = Field(default=None, max_length=64)
    # Legacy numeric selector retained for old router/bookmark clients only.
    branch_id: int | None = Field(default=None, gt=0)
    # Optional when the browser carries a signed customer-session cookie (for
    # example after coming back from /status to buy another package).
    mac_address: str | None = Field(default=None, min_length=1, max_length=32)


class PortalContextResponse(BaseModel):
    portal_token: str
    branch_id: int
    branch_slug: str = ""
    portal_key: str = ""
    mac_address: str
    expires_in: int


class PurchaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    plan_id: int = Field(gt=0)
    portal_token: str = Field(min_length=16, max_length=512)
    branch_slug: str | None = Field(default=None, max_length=64)
    portal_key: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(
        default=None,
        max_length=32,
        description="Optional; used only for the SMS backup copy of the voucher.",
    )


class PurchaseResponse(BaseModel):
    checkout_url: str | None = None
    reference: str
    voucher_code: str | None = None
    expires_at: datetime | None = None
    handoff_token: str | None = None
    payment_token: str | None = None


class PaymentStatusResponse(BaseModel):
    status: str
    voucher_code: str | None = None
    expires_at: datetime | None = None
    handoff_token: str | None = None
    message: str | None = None


class RedeemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    voucher_code: str = Field(min_length=1, max_length=64)
    portal_token: str = Field(min_length=16, max_length=512)
    branch_slug: str | None = Field(default=None, max_length=64)
    portal_key: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(
        default=None,
        max_length=32,
        description="Optional; only required by free-trial plans.",
    )


class RedeemResponse(BaseModel):
    voucher_code: str
    plan_id: int
    status: str
    expires_at: datetime | None
    handoff_token: str | None = None
    message: str = "Voucher activated. You are now online."


class SwitchVoucherRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    voucher_code: str = Field(min_length=1, max_length=64)
    switch_secret: str = Field(min_length=1, max_length=32)
    portal_token: str = Field(min_length=16, max_length=512)
    branch_slug: str | None = Field(default=None, max_length=64)
    portal_key: str | None = Field(default=None, max_length=64)

    @field_validator("switch_secret")
    @classmethod
    def _validate_switch_secret(cls, value: str) -> str:
        cleaned = normalise_switch_secret(value)
        if not re.fullmatch(r"[A-Z0-9]{8}", cleaned):
            raise ValueError("Switch secret must be 8 alphanumeric characters.")
        return cleaned


class SwitchVoucherResponse(BaseModel):
    status: str = "switched"
    expires_at: datetime | None = None
    handoff_token: str | None = None
    switched_devices: list[str] = Field(default_factory=list)
    cooldown_seconds: int = 0


class TrialOtpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    phone: str = Field(min_length=1, max_length=32)
    plan_id: int = Field(gt=0)
    branch_slug: str | None = Field(default=None, max_length=64)
    portal_key: str | None = Field(default=None, max_length=64)
    branch_id: int | None = Field(default=None, gt=0)
    portal_token: str = Field(min_length=16, max_length=512)


class TrialOtpVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    phone: str = Field(min_length=1, max_length=32)
    plan_id: int = Field(gt=0)
    branch_slug: str | None = Field(default=None, max_length=64)
    portal_key: str | None = Field(default=None, max_length=64)
    branch_id: int | None = Field(default=None, gt=0)
    code: str = Field(min_length=4, max_length=12)


class HandoffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    voucher_code: str = Field(min_length=1, max_length=64)
    handoff_token: str = Field(min_length=8, max_length=256)
    branch_slug: str | None = Field(default=None, max_length=64)
    portal_key: str | None = Field(default=None, max_length=64)


class HandoffResponse(BaseModel):
    username: str
    password: str
    router_login_url: str | None = None
    status_token: str | None = None


class WebhookResponse(BaseModel):
    status: str


# --------------------------------------------------------------- routes ---
_CODE_INPUT_RE = re.compile(r"^[A-Za-z0-9-]+$")


def _validated_voucher_code(raw: object) -> str:
    """Reject malformed/special-char codes before any DB access."""
    text = str(raw or "").strip()
    if not text or not _CODE_INPUT_RE.fullmatch(text):
        raise HTTPException(status_code=400, detail="invalid_voucher_code")
    try:
        return VoucherCode(text).value
    except VoucherCodeInvalid as exc:
        raise HTTPException(status_code=400, detail="invalid_voucher_code") from exc


def _require_portal_context(request: Request, portal_token: str) -> dict:
    context = verify_portal_context_token(portal_token)
    if context is None:
        raise VoucherError(
            "Portal context is invalid or expired. Reopen the portal from the hotspot."
        )
    issued_ip = context.get("ip")
    client_ip = _client_ip(request)
    if issued_ip and str(issued_ip) != str(client_ip):
        raise VoucherError("Portal context does not match this client.")
    return context


def _context_mac(context: dict) -> MacAddress:
    return MacAddress(str(context.get("mac") or ""))


def _context_branch_id(context: dict) -> int:
    try:
        branch_id = int(context.get("branch_id") or 0)
    except (TypeError, ValueError) as exc:
        raise VoucherError("Portal context branch is invalid.") from exc
    if branch_id <= 0:
        raise VoucherError("Portal context branch is invalid.")
    return branch_id


def _resolve_portal_branch_or_404(
    branches: BranchRepository, branch_slug: str, portal_key: str
):
    if not is_valid_portal_key(portal_key):
        raise HTTPException(status_code=404, detail="Branch portal not found.")
    branch = branches.get_by_portal(
        branch_slug=branch_slug, portal_key=portal_key
    )
    if branch is None or not branch.is_active:
        raise HTTPException(status_code=404, detail="Branch portal not found.")
    return branch


def _require_context_branch(
    branches: BranchRepository,
    context: dict,
    *,
    branch_slug: str | None = None,
    portal_key: str | None = None,
):
    if branches is None or not callable(getattr(branches, "get", None)):
        # Direct unit calls with a monkeypatched signed context.
        return None
    branch_id = _context_branch_id(context)
    if branch_slug is not None or portal_key is not None:
        branch = _resolve_portal_branch_or_404(
            branches, branch_slug or "", portal_key or ""
        )
        if int(branch.id or 0) != branch_id:
            raise HTTPException(status_code=404, detail="Branch portal not found.")
        return branch
    branch = branches.get(branch_id)
    if branch is None or not branch.is_active:
        raise HTTPException(status_code=404, detail="Branch portal not found.")
    token_slug = str(context.get("branch_slug") or "")
    token_key = str(context.get("portal_key") or "")
    if token_slug and token_key and (
        branch.branch_slug != token_slug or branch.portal_key != token_key
    ):
        raise HTTPException(status_code=404, detail="Branch portal not found.")
    return branch


def _voucher_active_macs(vouchers: VoucherRepository, voucher: object) -> set[str]:
    macs: set[str] = set()
    voucher_id = getattr(voucher, "id", None)
    lister = getattr(vouchers, "list_active_bindings", None)
    if callable(lister) and voucher_id is not None:
        try:
            bindings = lister(int(voucher_id)) or []
        except Exception:  # noqa: BLE001 - fall back to legacy alias
            bindings = []
        for binding in bindings:
            raw = (
                binding.get("mac_address")
                if isinstance(binding, dict)
                else getattr(binding, "mac_address", None)
            )
            if raw:
                macs.add(str(raw).strip().upper())
    if not macs:
        legacy = getattr(voucher, "active_mac", None)
        if legacy is not None:
            macs.add(str(legacy).strip().upper())
    return macs


def _enforce_trial_cap(
    vouchers: VoucherRepository, *, plan, window
) -> None:
    """Raise 429 when today's claims for this (plan, branch) hit the cap.

    Called inside `_trial_cap_guard`, with `lock=True` on the count so the
    read is a current read (it waits for, then sees, a claim committed by the
    request that held the lock before us).
    """
    cap = int(getattr(plan, "trial_daily_cap", 0) or 0)
    if cap <= 0:
        return
    claimed = vouchers.count_trial_claims_between(
        plan_id=plan.id,
        branch_id=plan.branch_id,
        start=window.start_utc,
        end=window.end_utc,
        lock=True,
    )
    if claimed >= cap:
        raise TrialDailyCapReached()


@contextmanager
def _trial_cap_guard(
    vouchers: VoucherRepository,
    *,
    plan_id: int,
    branch_id: int,
    day: str,
) -> Iterator[None]:
    """Serialise free-trial claims of one (plan, branch, local day) bucket.

    MySQL advisory lock: two customers claiming the last vouchers at the same
    moment can not both pass the cap check - the second one waits here and then
    reads the claim the first one committed (the count inside this block uses a
    locking read, so it sees the fresh row even in REPEATABLE READ).
    """
    if not vouchers.acquire_trial_cap_lock(
        plan_id=plan_id, branch_id=branch_id, day=day
    ):
        raise VoucherError(
            "A free-trial claim for this hotspot is already in progress. "
            "Please try again."
        )
    try:
        yield
    finally:
        vouchers.release_trial_cap_lock(
            plan_id=plan_id, branch_id=branch_id, day=day
        )


@router.post(
    "/portal/context",
    response_model=PortalContextResponse,
    dependencies=[Depends(enforce_purchase_rate_limit)],
    summary="Issue a signed branch/MAC context token for the hotspot portal",
)
def portal_context(
    payload: PortalContextRequest,
    request: Request,
    branches: BranchRepository = Depends(get_branch_repository),
    verifier: RouterMacVerifier = Depends(get_trial_verifier),
) -> PortalContextResponse:
    raw_mac = str(payload.mac_address or "").strip()
    if not raw_mac:
        cookie_session = verify_customer_token(
            request.cookies.get(CUSTOMER_SESSION_COOKIE)
        )
        if cookie_session is not None:
            raw_mac = str(cookie_session.get("mac") or "").strip()
    if not raw_mac:
        raise HTTPException(
            status_code=422,
            detail="A device MAC address or customer session is required.",
        )
    mac = MacAddress(raw_mac)
    if payload.branch_slug is not None or payload.portal_key is not None:
        branch = _resolve_portal_branch_or_404(
            branches,
            payload.branch_slug or "",
            payload.portal_key or "",
        )
    elif payload.branch_id is not None:
        branch = branches.get(payload.branch_id)
        if branch is None or not branch.is_active:
            raise HTTPException(
                status_code=404, detail="Branch portal not found."
            )
    else:
        raise HTTPException(status_code=404, detail="Branch portal not found.")
    if not verifier.verify(branch_id=int(branch.id or 0), mac=mac):
        raise VoucherError(
            "This device is not connected to the selected hotspot."
        )
    token = issue_portal_context_token(
        branch_id=int(branch.id or 0),
        mac=mac.value,
        client_ip=_client_ip(request),
        ttl_seconds=600,
        branch_slug=branch.branch_slug,
        portal_key=branch.portal_key,
    )
    return PortalContextResponse(
        portal_token=token,
        branch_id=int(branch.id or 0),
        branch_slug=branch.branch_slug,
        portal_key=branch.portal_key,
        mac_address=mac.value,
        expires_in=600,
    )


@router.post(
    "/purchase",
    response_model=PurchaseResponse,
    dependencies=[Depends(enforce_purchase_rate_limit)],
    summary="Start an ExpressPay checkout for a plan",
)
def purchase(
    payload: PurchaseRequest,
    response: Response,
    request: Request,
    devices=Depends(get_device_repository),
    branches: BranchRepository = Depends(get_branch_repository),
    plans: PlanRepository = Depends(get_plan_repository),
    vouchers: VoucherRepository = Depends(get_voucher_repository),
    payment: ExpressPayGateway = Depends(get_payment_gateway),
    ledger: RecordPendingTransactionHandler = Depends(get_record_pending_handler),
    redemption: RedemptionService = Depends(get_redemption_service),
    activity: VoucherTransactionRepository = Depends(
        get_voucher_transaction_repository
    ),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> PurchaseResponse:
    context = _require_portal_context(request, payload.portal_token)
    mac = _context_mac(context)
    branch = _require_context_branch(
        branches,
        context,
        branch_slug=payload.branch_slug,
        portal_key=payload.portal_key,
    )
    context_branch_id = (
        int(branch.id or 0) if branch is not None else _context_branch_id(context)
    )

    purchase_keys = [public_purchase_mac_key(mac.value)]
    if payload.phone:
        try:
            phone_identity = normalise_phone_e164(payload.phone)
        except Exception:  # noqa: BLE001 - still rate-limit malformed phones
            phone_identity = payload.phone.strip()
        if phone_identity:
            purchase_keys.append(public_purchase_phone_key(phone_identity))
    _consume_or_raise(
        limiter,
        purchase_keys,
        limit=get_settings().public_purchase_rate_limit_attempts,
    )

    plan = plans.get(payload.plan_id)
    if plan is None:
        raise PlanNotFound("The selected plan is not available.")
    if not plan.is_active:
        raise PlanInactive()
    if plan.id is None:  # pragma: no cover
        raise PlanNotFound()
    if int(plan.branch_id) != context_branch_id:
        raise VoucherError("The selected plan does not belong to this hotspot.")

    if plan.plan_type.value == "FREE_TRIAL":
        if not payload.phone:
            raise TrialPhoneRequired()
        phone = normalise_phone_e164(payload.phone)
        if not vouchers.phone_is_verified(
            phone=phone,
            plan_id=plan.id,
            branch_id=plan.branch_id,
            now=utcnow(),
        ):
            raise TrialPhoneNotVerified()
        if vouchers.trial_claim_exists(
            plan_id=plan.id,
            branch_id=plan.branch_id,
            mac_address=mac.value,
            phone=phone,
        ):
            # The claim may be from a previous attempt whose response was lost
            # (slow RADIUS provisioning / network drop). If the voucher is
            # still valid on this device, resume it instead of rejecting.
            existing = vouchers.find_resumable_trial_voucher(
                plan_id=plan.id,
                branch_id=plan.branch_id,
                mac_address=mac.value,
                phone=phone,
                now=utcnow(),
            )
            if existing is None or existing.id is None:
                raise TrialAlreadyClaimed()
            reference = f"TRIAL-{uuid4().hex[:16].upper()}"
            record_attempt(
                activity,
                code=existing.code.value,
                channel=CHANNEL_ONLINE,
                result=RESULT_ALREADY_ACTIVE,
                mac_address=mac.value,
                voucher_id=existing.id,
                branch_id=existing.branch_id,
                plan_id=plan.id,
                plan=plan,
                payment_ref=reference,
                amount_minor=0,
            )
            handoff_token = _issue_portal_session(
                response=response,
                vouchers=vouchers,
                voucher_id=existing.id,
                mac=mac,
                branch_id=existing.branch_id,
                router_id=_resolve_router_id(devices, existing.branch_id),
                request=request,
            )
            return PurchaseResponse(
                checkout_url=None,
                reference=reference,
                voucher_code=existing.code.formatted,
                expires_at=existing.expires_at,
                handoff_token=handoff_token,
            )
        # The daily cap is a *local calendar day* (APP_TIMEZONE), so it resets
        # at local midnight instead of rolling 24h from the last claim.
        window = local_day_window(get_settings().app_timezone, days=1)
        cap = int(plan.trial_daily_cap or 0)
        cap_guard = (
            _trial_cap_guard(
                vouchers,
                plan_id=plan.id,
                branch_id=plan.branch_id,
                day=window.local_dates[-1].isoformat(),
            )
            if cap > 0
            else nullcontext()
        )
        with cap_guard:
            if cap > 0:
                _enforce_trial_cap(vouchers, plan=plan, window=window)
            # Reuse the on-demand voucher minting used by paid plans: a
            # verified free-trial claim must never be rejected just because no
            # trial batch was pre-generated. The mint labels it
            # "Free trial - <date>" (not "Online sale") because the plan type
            # is FREE_TRIAL. Phone verification, identity and daily cap were
            # checked above, so only a genuinely eligible claim reaches this
            # mint.
            mint = GenerateSaleVoucherHandler(plans=plans, vouchers=vouchers)
            mint.ensure_stock(plan.id)
            reference = f"TRIAL-{uuid4().hex[:16].upper()}"
            try:
                voucher = redemption.redeem_available(
                    plan_id=plan.id, mac=mac, phone=phone
                )
            except NoVoucherAvailable:
                # Another claim drained the last UNUSED voucher between the
                # stock check and the claim; mint one more so this verified
                # claim wins.
                mint.mint_one(plan.id)
                voucher = redemption.redeem_available(
                    plan_id=plan.id, mac=mac, phone=phone
                )
            record_attempt(
                activity,
                code=voucher.code.value,
                channel=CHANNEL_ONLINE,
                result=RESULT_SUCCESS,
                mac_address=mac.value,
                voucher_id=voucher.id,
                branch_id=voucher.branch_id,
                plan_id=plan.id,
                plan=plan,
                payment_ref=reference,
                amount_minor=0,
            )
        handoff_token = _issue_portal_session(
            response=response,
            vouchers=vouchers,
            voucher_id=voucher.id,
            mac=mac,
            branch_id=voucher.branch_id,
            router_id=_resolve_router_id(devices, voucher.branch_id),
            request=request,
        )
        return PurchaseResponse(
            checkout_url=None,
            reference=reference,
            voucher_code=voucher.code.formatted,
            expires_at=voucher.expires_at,
            handoff_token=handoff_token,
        )

    # A plan does not need a pre-generated batch to be sold: mint one voucher
    # on the first sale (an "Online sale - <date>" batch) so empty stock can
    # never block the checkout. It stays UNUSED until the payment succeeds.
    GenerateSaleVoucherHandler(plans=plans, vouchers=vouchers).ensure_stock(
        plan.id
    )
    if vouchers.count_available(plan.id) < 1:
        # Minting failed (Redis/DB hiccup); still never take money for nothing.
        raise VouchersSoldOut()

    reference = uuid4().hex[:16].upper()
    settings = get_settings()
    payment_token = issue_payment_return_token(
        reference=reference,
        branch_id=int(plan.branch_id),
        mac=mac.value,
        client_ip=_client_ip(request),
    )
    return_url = _payment_return_url(
        base=settings.expresspay_return_url,
        branch=branch,
        branch_id=int(plan.branch_id),
        mac=mac.value,
        reference=reference,
        payment_token=payment_token,
    )
    session = payment.create_checkout(
        plan_id=plan.id,
        plan_name=plan.name,
        price_minor=plan.price_minor,
        currency=plan.currency,
        mac_address=mac.value,
        phone=payload.phone,
        reference=reference,
        return_url=return_url,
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
        checkout_url=session.checkout_url,
        reference=session.reference,
        payment_token=payment_token,
    )


def _payment_return_url(
    *,
    base: str,
    branch_id: int,
    branch=None,
    mac: str,
    reference: str,
    payment_token: str,
) -> str | None:
    """Return the browser to the same branch portal after ExpressPay.

    ExpressPay appends ``?order-id=<ref>&token=<ws_token>`` to whatever
    redirect-url it is given. A query string of our own would therefore turn
    the return URL into ``...?payment_token=X?order-id=...`` and the portal
    could never verify the signed payment token. Keep the return URL path-only
    so ExpressPay's appended query is harmless on every return path
    (automatic redirect, "I Have Paid", "Go back to Merchant").
    """
    cleaned = (base or "").strip()
    if not cleaned:
        return None
    portal_path = (
        branch_portal_path(branch.branch_slug, branch.portal_key)
        if branch is not None
        else f"/b/{int(branch_id)}"
    )
    return (
        f"{cleaned.rstrip('/')}{portal_path}"
        f"/pay/{reference}/{payment_token}"
    )


def _payment_verify_allowed(reference: str) -> bool:
    """Allow one ExpressPay query per payment reference every few seconds."""
    try:
        return bool(
            get_redis().set(
                f"payment:verify:{reference}", "1", nx=True, ex=3
            )
        )
    except Exception:  # noqa: BLE001 - Redis down must not block payment status
        return True


def _refresh_paid_transaction(
    transaction: Transaction,
    *,
    repository: SqlAlchemyTransactionRepository,
    gateway: ExpressPayFinanceGateway,
    publisher: PaymentSucceededPublisher,
) -> None:
    """Verify a pending payment immediately and retry fulfillment if needed."""
    if transaction.status is TransactionStatus.PENDING and _payment_verify_allowed(
        transaction.express_pay_ref
    ):
        try:
            verification = gateway.verify_payment(
                transaction.express_pay_token or ""
            )
        except Exception:  # noqa: BLE001 - polling stays best-effort
            logger.exception(
                "ExpressPay status check failed for %s",
                transaction.express_pay_ref,
            )
            verification = None
        if verification is not None:
            if verification.status == "failed":
                transaction.mark_failed()
                repository.update(transaction)
            elif verification.status == "paid":
                try:
                    validate_payment_verification(transaction, verification)
                except Exception:  # noqa: BLE001
                    logger.exception(
                        "ExpressPay verification mismatch for %s",
                        transaction.express_pay_ref,
                    )
                else:
                    transaction.mark_success(paid_at=utcnow())
                    repository.update(transaction)

    if (
        transaction.status is TransactionStatus.SUCCESS
        and transaction.fulfillment_status is not FulfillmentStatus.DONE
    ):
        try:
            fulfill_transaction(
                transaction=transaction,
                publisher=publisher,
                repository=repository,
            )
        except Exception:  # noqa: BLE001 - the browser keeps polling
            logger.exception(
                "Voucher fulfillment retry failed for %s",
                transaction.express_pay_ref,
            )


@router.get(
    "/payment/status",
    response_model=PaymentStatusResponse,
    summary="Poll a paid checkout and auto-login once provisioned",
)
def payment_status(
    request: Request,
    response: Response,
    payment_ref: str = Query(min_length=1, max_length=64),
    payment_token: str = Query(min_length=8, max_length=512),
    vouchers: VoucherRepository = Depends(get_voucher_repository),
    devices=Depends(get_device_repository),
    transactions: SqlAlchemyTransactionRepository = Depends(
        get_finance_transaction_repository
    ),
    gateway: ExpressPayFinanceGateway = Depends(get_finance_payment_gateway),
    publisher=Depends(get_payment_succeeded_publisher),
) -> PaymentStatusResponse:
    claims = verify_payment_return_token(payment_token)
    if claims is None:
        raise HTTPException(
            status_code=403,
            detail="Payment status token is invalid or expired.",
        )
    if str(claims.get("reference") or "") != payment_ref:
        raise HTTPException(status_code=403, detail="Payment reference mismatch.")
    issued_ip = claims.get("ip")
    client_ip = _client_ip(request)
    if issued_ip and client_ip and str(issued_ip) != str(client_ip):
        raise HTTPException(status_code=403, detail="Payment return IP mismatch.")

    try:
        token_mac = MacAddress(str(claims.get("mac") or ""))
        token_branch_id = int(claims.get("branch_id") or 0)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=403, detail="Payment return token is invalid."
        ) from exc
    if token_branch_id <= 0:
        raise HTTPException(status_code=403, detail="Payment return token is invalid.")

    transaction = transactions.get_by_ref(payment_ref)
    if transaction is None:
        raise HTTPException(status_code=404, detail="Payment not found.")
    if (
        transaction.mac_address
        and str(transaction.mac_address).upper() != token_mac.value.upper()
    ):
        raise HTTPException(status_code=403, detail="Payment return device mismatch.")

    _refresh_paid_transaction(
        transaction,
        repository=transactions,
        gateway=gateway,
        publisher=publisher,
    )

    if transaction.status is TransactionStatus.FAILED:
        return PaymentStatusResponse(
            status="failed",
            message="Payment was not completed. Please try again.",
        )
    if transaction.status is not TransactionStatus.SUCCESS:
        return PaymentStatusResponse(status="pending")
    if (
        transaction.fulfillment_status is not FulfillmentStatus.DONE
        or not transaction.voucher_id
    ):
        return PaymentStatusResponse(status="pending")

    voucher = vouchers.get(transaction.voucher_id)
    if voucher is None or voucher.id is None:
        return PaymentStatusResponse(status="pending")
    if int(voucher.branch_id) != token_branch_id:
        raise HTTPException(status_code=403, detail="Payment return branch mismatch.")

    active_mac = voucher.active_mac or token_mac
    handoff_token = _issue_portal_session(
        response=response,
        vouchers=vouchers,
        voucher_id=voucher.id,
        mac=MacAddress(str(active_mac)),
        branch_id=voucher.branch_id,
        router_id=_resolve_router_id(devices, voucher.branch_id),
        request=request,
    )
    return PaymentStatusResponse(
        status="paid",
        voucher_code=voucher.code.formatted,
        expires_at=voucher.expires_at,
        handoff_token=handoff_token,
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
    handler: ProcessWebhook = Depends(get_process_webhook_handler),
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
    request: Request,
    response: Response,
    devices=Depends(get_device_repository),
    branches: BranchRepository = Depends(get_branch_repository),
    handler: RedeemVoucherHandler = Depends(get_redeem_handler),
    vouchers: VoucherRepository = Depends(get_voucher_repository),
    plans: PlanRepository = Depends(get_plan_repository),
    activity: VoucherTransactionRepository = Depends(
        get_voucher_transaction_repository
    ),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> RedeemResponse:
    context = _require_portal_context(request, payload.portal_token)
    mac = _context_mac(context)
    branch = _require_context_branch(
        branches,
        context,
        branch_slug=payload.branch_slug,
        portal_key=payload.portal_key,
    )
    context_branch_id = (
        int(branch.id or 0) if branch is not None else _context_branch_id(context)
    )

    # Strict canonicalization: SQLi/special-char payloads are rejected here,
    # before any voucher lookup or rate-limit key touches the database.
    canonical = _validated_voucher_code(payload.voucher_code)

    settings = get_settings()
    _consume_or_raise(
        limiter,
        [public_redeem_mac_key(mac.value)],
        limit=settings.public_redeem_rate_limit_attempts,
        cooldown_seconds=settings.public_redeem_cooldown_seconds,
        fail_closed=True,
    )

    prior = vouchers.get_by_code(canonical) if canonical else None
    plan = plans.get(prior.plan_id) if prior is not None else None
    if prior is not None and int(prior.branch_id) != context_branch_id:
        # A code from another branch is indistinguishable from a bad code on
        # the public surface; the audit keeps the real reason.
        recorded = record_attempt(
            activity,
            code=canonical,
            channel=CHANNEL_MANUAL,
            result=RESULT_FAILED,
            mac_address=mac.value,
            voucher_id=prior.id if prior is not None else None,
            branch_id=prior.branch_id,
            plan_id=prior.plan_id,
            plan=plan,
            failure_reason=REASON_WRONG_BRANCH,
        )
        if recorded is not None:
            activity.commit()
        logger.info(
            "public redeem rejected: code=%s reason=%s",
            _masked_code(canonical),
            REASON_WRONG_BRANCH,
        )
        raise _public_invalid_voucher()

    try:
        voucher = handler.handle(
            RedeemVoucherCommand(
                voucher_code=canonical,
                mac_address=mac.value,
                phone=payload.phone,
            )
        )
    except VoucherError as error:
        reason = failure_reason(error)
        recorded = record_attempt(
            activity,
            code=canonical,
            channel=CHANNEL_MANUAL,
            result=RESULT_FAILED,
            mac_address=mac.value,
            voucher_id=prior.id if prior is not None else None,
            branch_id=prior.branch_id if prior is not None else None,
            plan_id=prior.plan_id if prior is not None else None,
            plan=plan,
            failure_reason=reason,
        )
        if recorded is not None:
            # The 4xx rolls the request transaction back; keep the audit row.
            activity.commit()
        logger.info(
            "public redeem rejected: code=%s reason=%s",
            _masked_code(canonical),
            reason,
        )
        if isinstance(error, _GENERIC_REDEEM_ERRORS):
            raise _public_invalid_voucher() from error
        raise

    # Re-entering a code this device already holds is not a new sale.
    already_active = prior is not None and prior.status in (
        VoucherStatus.USED,
        VoucherStatus.IN_USE,
    )
    record_attempt(
        activity,
        code=voucher.code,
        channel=CHANNEL_MANUAL,
        result=RESULT_ALREADY_ACTIVE if already_active else RESULT_SUCCESS,
        mac_address=mac.value,
        voucher_id=voucher.id,
        branch_id=voucher.branch_id,
        plan_id=voucher.plan_id,
        plan=plan,
    )
    handoff_token = _issue_portal_session(
        response=response,
        vouchers=vouchers,
        voucher_id=voucher.id,
        mac=mac,
        branch_id=voucher.branch_id,
        router_id=_resolve_router_id(devices, voucher.branch_id),
        request=request,
    )
    return RedeemResponse(
        voucher_code=voucher.formatted_code,
        plan_id=voucher.plan_id,
        status=voucher.status,
        expires_at=voucher.expires_at,
        handoff_token=handoff_token,
    )


@router.post(
    "/voucher/switch",
    response_model=SwitchVoucherResponse,
    summary="Explicitly switch an active voucher to this verified device",
)
def switch_voucher_session(
    payload: SwitchVoucherRequest,
    request: Request,
    response: Response,
    session=Depends(get_db),
    devices=Depends(get_device_repository),
    branches: BranchRepository = Depends(get_branch_repository),
    plans: PlanRepository = Depends(get_plan_repository),
    vouchers: VoucherRepository = Depends(get_voucher_repository),
    handler: SwitchVoucherSessionHandler = Depends(get_switch_voucher_handler),
    activity: VoucherTransactionRepository = Depends(
        get_voucher_transaction_repository
    ),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> SwitchVoucherResponse:
    context = _require_portal_context(request, payload.portal_token)
    mac = _context_mac(context)
    branch = _require_context_branch(
        branches,
        context,
        branch_slug=payload.branch_slug,
        portal_key=payload.portal_key,
    )
    context_branch_id = (
        int(branch.id or 0) if branch is not None else _context_branch_id(context)
    )
    canonical = _validated_voucher_code(payload.voucher_code)

    settings = get_settings()
    _consume_or_raise(
        limiter,
        [
            public_switch_ip_key(_client_ip(request)),
            public_switch_voucher_key(canonical),
        ],
        limit=settings.public_redeem_rate_limit_attempts,
        cooldown_seconds=settings.voucher_switch_cooldown_seconds,
        fail_closed=True,
    )

    prior = vouchers.get_by_code(canonical) if canonical else None
    plan = plans.get(prior.plan_id) if prior is not None else None

    try:
        result = handler.handle(
            SwitchVoucherSessionCommand(
                voucher_code=canonical,
                branch_id=context_branch_id,
                mac_address=mac.value,
                switch_secret=normalise_switch_secret(payload.switch_secret),
            )
        )
    except VoucherError as error:
        # Discard any partial DB mutation from a failed switch before writing
        # the audit row, so binding/RADIUS state rolls back cleanly.
        rollback = getattr(session, "rollback", None)
        if callable(rollback):
            rollback()
        reason = failure_reason(error)
        recorded = record_attempt(
            activity,
            code=canonical,
            channel=CHANNEL_MANUAL,
            result=RESULT_FAILED,
            mac_address=mac.value,
            voucher_id=prior.id if prior is not None else None,
            branch_id=(
                prior.branch_id if prior is not None else context_branch_id
            ),
            plan_id=prior.plan_id if prior is not None else None,
            plan=plan,
            failure_reason=reason,
        )
        if recorded is not None:
            activity.commit()
        logger.info(
            "public switch rejected: code=%s reason=%s",
            _masked_code(canonical),
            reason,
        )
        raise

    voucher = result.voucher
    if voucher.id is None:
        raise VoucherNotFound()
    record_attempt(
        activity,
        code=voucher.code,
        channel=CHANNEL_MANUAL,
        result=RESULT_SWITCHED,
        mac_address=mac.value,
        voucher_id=voucher.id,
        branch_id=voucher.branch_id,
        plan_id=voucher.plan_id,
        plan=plan,
    )
    handoff_token = _issue_portal_session(
        response=response,
        vouchers=vouchers,
        voucher_id=voucher.id,
        mac=mac,
        branch_id=voucher.branch_id,
        router_id=_resolve_router_id(devices, voucher.branch_id),
        request=request,
    )
    return SwitchVoucherResponse(
        status="switched",
        expires_at=voucher.expires_at,
        handoff_token=handoff_token,
        switched_devices=result.switched_devices,
        cooldown_seconds=result.cooldown_seconds,
    )


def _require_trial_plan(plans: PlanRepository, plan_id: int) -> object:
    plan = plans.get(plan_id)
    if plan is None:
        raise PlanNotFound("The selected plan is not available.")
    if not plan.is_active:
        raise PlanInactive()
    if plan.plan_type.value != "FREE_TRIAL":
        raise VoucherError("This plan is not a free trial.")
    return plan


@router.post(
    "/trial/otp/request",
    summary="Send a free-trial phone verification code",
)
def request_trial_otp(
    payload: TrialOtpRequest,
    request: Request,
    branches: BranchRepository = Depends(get_branch_repository),
    plans: PlanRepository = Depends(get_plan_repository),
    vouchers: VoucherRepository = Depends(get_voucher_repository),
    sms=Depends(get_sms_gateway),
) -> dict[str, bool]:
    context = _require_portal_context(request, payload.portal_token)
    mac = _context_mac(context)
    branch = _require_context_branch(
        branches,
        context,
        branch_slug=payload.branch_slug,
        portal_key=payload.portal_key,
    )
    context_branch_id = (
        int(branch.id or 0) if branch is not None else _context_branch_id(context)
    )
    plan = _require_trial_plan(plans, payload.plan_id)
    if payload.branch_id is not None and payload.branch_id != context_branch_id:
        raise HTTPException(status_code=404, detail="Branch portal not found.")
    if plan.branch_id != context_branch_id:
        raise VoucherError("The selected trial does not belong to this branch.")
    phone = normalise_phone_e164(payload.phone)
    code = f"{secrets.randbelow(1_000_000):06d}"
    vouchers.create_phone_otp(
        phone=phone,
        plan_id=plan.id,
        branch_id=plan.branch_id,
        mac_address=mac.value,
        code=code,
        expires_at=utcnow() + timedelta(minutes=10),
    )
    sms.send_otp(phone=phone, code=code, ttl_seconds=600)
    return {"sent": True}


@router.post(
    "/trial/otp/verify",
    summary="Verify a free-trial phone verification code",
)
def verify_trial_otp(
    payload: TrialOtpVerifyRequest,
    branches: BranchRepository = Depends(get_branch_repository),
    plans: PlanRepository = Depends(get_plan_repository),
    vouchers: VoucherRepository = Depends(get_voucher_repository),
) -> dict[str, bool]:
    if payload.branch_slug is not None or payload.portal_key is not None:
        branch = _resolve_portal_branch_or_404(
            branches,
            payload.branch_slug or "",
            payload.portal_key or "",
        )
        branch_id = int(branch.id or 0)
    elif payload.branch_id is not None:
        branch = branches.get(payload.branch_id)
        if branch is None or not branch.is_active:
            raise HTTPException(
                status_code=404, detail="Branch portal not found."
            )
        branch_id = int(branch.id or 0)
    else:
        raise HTTPException(status_code=404, detail="Branch portal not found.")
    plan = _require_trial_plan(plans, payload.plan_id)
    if plan.branch_id != branch_id:
        raise VoucherError("The selected trial does not belong to this branch.")
    phone = normalise_phone_e164(payload.phone)
    if not vouchers.verify_phone_otp(
        phone=phone,
        plan_id=plan.id,
        branch_id=plan.branch_id,
        code=payload.code.strip(),
        now=utcnow(),
    ):
        raise VoucherError("Invalid or expired verification code.")
    return {"verified": True}


@router.post(
    "/handoff",
    response_model=HandoffResponse,
    summary="Exchange a short-lived token for router credentials",
)
def handoff(
    payload: HandoffRequest,
    request: Request,
    response: Response = None,  # type: ignore[assignment]
    vouchers: VoucherRepository = Depends(get_voucher_repository),
    branches: BranchRepository = Depends(get_branch_repository),
    devices=Depends(get_device_repository),
    adapter_factory=Depends(get_adapter_factory),
) -> HandoffResponse:
    token = request.cookies.get(CUSTOMER_SESSION_COOKIE)
    session = verify_customer_token(token)
    if session is None:
        logger.warning(
            "public_handoff_auth_rejected reason=%s path=%s client_ip=%s",
            customer_token_failure_reason(token),
            request.url.path,
            _client_ip(request),
        )
        raise HTTPException(status_code=401, detail="Customer session required.")
    if customer_token_is_read_only(session):
        raise HTTPException(
            status_code=403, detail="Read-only status sessions cannot connect devices."
        )
    issued_ip = session.get("ip")
    client_ip = _client_ip(request)
    if issued_ip and client_ip and str(issued_ip) != str(client_ip):
        # The signed cookie remains bound to voucher + MAC + branch. A captive
        # portal / Cloudflare / mobile-NAT transition may legitimately change
        # the apparent client IP between steps, so log it but do not reject.
        logger.info(
            "public handoff client IP changed voucher_id=%s branch_id=%s "
            "issued_ip=%s client_ip=%s",
            session.get("voucher_id"),
            session.get("branch_id"),
            issued_ip,
            client_ip,
        )
    try:
        canonical = VoucherCode(payload.voucher_code).value
    except VoucherCodeInvalid as exc:
        raise _public_invalid_voucher() from exc
    voucher = vouchers.get_by_code(canonical)
    if voucher is None or voucher.status in (
        VoucherStatus.EXPIRED,
        VoucherStatus.VOID,
    ):
        logger.info(
            "public handoff rejected: code=%s reason=%s",
            _masked_code(canonical),
            voucher.status.value if voucher is not None else "NOT_FOUND",
        )
        raise _public_invalid_voucher()
    if int(session.get("voucher_id") or 0) != int(voucher.id or 0):
        logger.info(
            "public handoff rejected: code=%s reason=%s",
            _masked_code(canonical),
            "VOUCHER_MISMATCH",
        )
        raise _public_invalid_voucher()
    if int(session.get("branch_id") or 0) != int(voucher.branch_id):
        logger.info(
            "public handoff rejected: code=%s reason=%s",
            _masked_code(canonical),
            "BRANCH_MISMATCH",
        )
        raise _public_invalid_voucher()
    session_mac = str(session.get("mac") or "")
    allowed_macs = _voucher_active_macs(vouchers, voucher)
    if not session_mac or session_mac.upper() not in allowed_macs:
        logger.info(
            "public handoff rejected: code=%s reason=%s",
            _masked_code(canonical),
            "MAC_MISMATCH",
        )
        raise _public_invalid_voucher()
    if not vouchers.consume_handoff_token(
        token=payload.handoff_token, voucher_id=voucher.id, now=utcnow()
    ):
        raise HTTPException(status_code=403, detail="Handoff token is invalid or expired.")
    voucher.ensure_radius_credentials()
    branch = branches.get(voucher.branch_id)
    if payload.branch_slug is not None or payload.portal_key is not None:
        resolved = _resolve_portal_branch_or_404(
            branches,
            payload.branch_slug or "",
            payload.portal_key or "",
        )
        if int(resolved.id or 0) != int(voucher.branch_id):
            raise HTTPException(status_code=404, detail="Branch portal not found.")
        branch = resolved
    # The browser must post to the router address on the client's own hotspot
    # subnet; the device's management/tunnel IP is not reachable from the VLAN.
    login_url = resolve_router_login_url(
        branch=branch,
        mac_address=session_mac,
        devices=devices,
        adapter_factory=adapter_factory,
    )
    settings = get_settings()
    now = utcnow()
    ttl = voucher_session_ttl_seconds(
        voucher,
        now=now,
        fallback_seconds=settings.resolved_customer_cookie_ttl_seconds,
    )
    if ttl <= 0:
        ttl = settings.resolved_customer_cookie_ttl_seconds
    if response is not None:
        _set_customer_session_cookie(
            response,
            issue_customer_token(
                voucher_id=int(voucher.id or session.get("voucher_id") or 0),
                mac=session_mac,
                branch_id=int(voucher.branch_id),
                router_id=session.get("router_id"),
                client_ip=_client_ip(request),
                ttl_seconds=ttl,
            ),
            max_age=ttl,
        )
    status_token = issue_status_handoff_token(
        voucher_id=int(voucher.id or session.get("voucher_id") or 0),
        voucher_code=voucher.code.value,
        mac=session_mac,
        branch_id=int(voucher.branch_id),
        router_id=session.get("router_id"),
        expires_at=voucher_session_expiry(voucher),
        duration_seconds=voucher_session_duration_seconds(voucher),
        now=now,
    )
    return HandoffResponse(
        username=voucher.radius_username or voucher.code.value,
        password=voucher.radius_password or "",
        router_login_url=login_url,
        status_token=status_token,
    )
