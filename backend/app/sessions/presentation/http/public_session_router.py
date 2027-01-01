"""Authenticated customer session endpoints, mounted at `/api/v1/public`.

    GET  /public/session?mac_address=AA:BB:...   live plan/usage snapshot
    POST /public/session/logout                  disconnect this MAC

Both require the signed customer-session cookie issued at redeem/purchase and
bound to voucher + MAC + branch + issuing IP. The legacy `?mac=` portal URL is
not proof of ownership.
"""

from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.admin.controller import get_rate_limiter
from app.core.config import get_settings
from app.devices.presentation.http.infrastructure_router import (
    get_adapter_factory,
    get_device_repository,
)
from app.sessions.application.commands.customer_logout import (
    CustomerLogoutCommand,
    CustomerLogoutHandler,
    CustomerLogoutOutcome,
)
from app.sessions.application.queries.customer_session import (
    GetCustomerSessionHandler,
)
from app.sessions.infrastructure.network.router_session_provider import (
    RouterLiveSessionProvider,
)
from app.sessions.infrastructure.persistence.sqlalchemy.customer_session_repo import (
    SqlAlchemyCustomerSessionReader,
)
from app.sessions.presentation.http.session_router import (
    KickSessionHandler,
    get_kick_handler,
)
from app.shared.customer_auth import (
    CUSTOMER_SESSION_COOKIE,
    customer_token_failure_reason,
    customer_token_is_read_only,
    issue_customer_token,
    set_customer_session_cookie,
    verify_customer_token,
    verify_status_exchange_token,
    voucher_session_expiry,
    voucher_session_ttl_seconds,
)
from app.shared.clock import utcnow
from app.shared.persistence.dependencies import get_db
from app.shared.rate_limiter import (
    RateLimiter,
    RateLimitExceeded,
    RateLimitPolicy,
    public_session_identity_key,
    public_session_ip_key,
    public_session_lookup_key,
    resolve_client_ip,
)
from app.vouchers.domain.entities.voucher import VoucherStatus
from app.vouchers.domain.exceptions import VoucherCodeInvalid
from app.vouchers.domain.value_objects.mac_address import MacAddress
from app.vouchers.domain.value_objects.voucher_code import VoucherCode
from app.vouchers.infrastructure.network.coa_sender import PyradCoaSender
from app.vouchers.infrastructure.network.radius_provisioner import (
    SqlRadiusProvisioner,
)
from app.vouchers.infrastructure.network.routeros_antitether import (
    RouteroSAntiTethering,
)
from app.vouchers.presentation.http.voucher_router import get_voucher_repository

router = APIRouter(prefix="/public", tags=["public-session"])
logger = logging.getLogger(__name__)


# ------------------------------------------------------------ composition ---
def get_live_session_provider(
    devices=Depends(get_device_repository),
    adapters=Depends(get_adapter_factory),
) -> RouterLiveSessionProvider:
    return RouterLiveSessionProvider(devices=devices, adapter_factory=adapters)


def get_customer_session_handler(
    live_reader: RouterLiveSessionProvider = Depends(get_live_session_provider),
) -> GetCustomerSessionHandler:
    return GetCustomerSessionHandler(
        reader=SqlAlchemyCustomerSessionReader(),
        live_reader=live_reader,
        accounting_fresh_seconds=get_settings().public_session_accounting_fresh_seconds,
    )


def get_coa_sender() -> PyradCoaSender:
    return PyradCoaSender()


def get_customer_logout_handler(
    vouchers=Depends(get_voucher_repository),
    coa_sender: PyradCoaSender = Depends(get_coa_sender),
    live_reader: RouterLiveSessionProvider = Depends(get_live_session_provider),
    kick_handler: KickSessionHandler = Depends(get_kick_handler),
    devices=Depends(get_device_repository),
    adapter_factory=Depends(get_adapter_factory),
    session=Depends(get_db),
) -> CustomerLogoutHandler:
    return CustomerLogoutHandler(
        vouchers=vouchers,
        coa_sender=coa_sender,
        live_reader=live_reader,
        kick_handler=kick_handler,
        radius_provisioner=SqlRadiusProvisioner(session),
        anti_tethering=RouteroSAntiTethering(devices, adapter_factory),
    )


def _client_ip(request: Request) -> str:
    settings = get_settings()
    peer = request.client.host if request.client else None
    return resolve_client_ip(peer, request.headers, settings.trusted_proxy_list)


def enforce_session_rate_limit(
    request: Request,
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> None:
    settings = get_settings()
    if not settings.public_rate_limit_enabled:
        return
    result = limiter.consume(
        [public_session_ip_key(_client_ip(request))],
        policy=RateLimitPolicy(
            limit=settings.public_session_ip_rate_limit_attempts,
            window_seconds=settings.public_rate_limit_window_seconds,
        ),
        # Session polling is a read: keep it available during a Redis outage.
        # (Redeem/purchase remain fail-closed.)
        fail_closed=False,
    )
    if not result.allowed:
        raise RateLimitExceeded(
            retry_after=result.retry_after,
            message="Too many requests. Please try again shortly.",
        )


def _enforce_session_identity_rate_limit(
    limiter: RateLimiter, session: dict
) -> None:
    settings = get_settings()
    if not settings.public_rate_limit_enabled:
        return
    identity = (
        f"{session.get('voucher_id') or 'unknown'}:"
        f"{str(session.get('mac') or '').upper()}"
    )
    result = limiter.consume(
        [public_session_identity_key(identity)],
        policy=RateLimitPolicy(
            limit=settings.public_session_rate_limit_attempts,
            window_seconds=settings.public_rate_limit_window_seconds,
        ),
        # Cookie-bound bucket: explicit fail-open on Redis failure for reads.
        fail_closed=False,
    )
    if not result.allowed:
        raise RateLimitExceeded(
            retry_after=result.retry_after,
            message="Too many requests. Please try again shortly.",
        )


# -------------------------------------------------------------- contracts ---
class CustomerSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: str
    branch_id: int | None
    branch_name: str | None = None
    branch_location: str | None = None
    branch_slug: str | None = None
    portal_key: str | None = None
    voucher_code: str | None
    billing: str | None
    max_devices: int | None
    started_at: datetime | None
    expires_at: datetime | None
    used_seconds: int
    remaining_seconds: int | None
    allowance_seconds: int | None
    bytes_in: int
    bytes_out: int
    client_ip: str | None
    live: bool = False
    router_reachable: bool = False
    last_updated: datetime | None = None
    data_limit_gb: float | None = None
    data_limit_bytes: int | None = None
    bytes_used: int = 0
    bytes_remaining: int | None = None
    remaining_bytes: int | None = None
    data_used_gb: float = 0.0
    data_remaining_gb: float | None = None
    plan_name: str | None = None
    read_only: bool = False


class LogoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Optional: when omitted the MAC is derived from the signed cookie.
    mac_address: str | None = Field(default=None, min_length=1, max_length=32)


class LogoutResponse(BaseModel):
    kicked: bool


class SessionExchangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    token: str = Field(min_length=8, max_length=4096)


class SessionLookupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    voucher_code: str = Field(min_length=1, max_length=64)


# ----------------------------------------------------------------- routes ---
def _require_customer_session(request: Request) -> dict:
    token = request.cookies.get(CUSTOMER_SESSION_COOKIE)
    session = verify_customer_token(token)
    if session is None:
        reason = customer_token_failure_reason(token)
        logger.warning(
            "public_session_auth_rejected reason=%s path=%s client_ip=%s",
            reason,
            request.url.path,
            _client_ip(request),
        )
        raise HTTPException(status_code=401, detail="Customer session required.")
    return session


def _verify_binding(request: Request, session: dict, mac: MacAddress) -> None:
    if str(session.get("mac") or "").upper() != str(mac).upper():
        logger.warning(
            "public_session_binding_rejected reason=MAC_MISMATCH path=%s "
            "voucher_id=%s branch_id=%s router_id=%s",
            request.url.path,
            session.get("voucher_id"),
            session.get("branch_id"),
            session.get("router_id"),
        )
        raise HTTPException(status_code=403, detail="Session MAC mismatch.")
    issued_ip = session.get("ip")
    client_ip = _client_ip(request)
    if issued_ip and client_ip and str(issued_ip) != str(client_ip):
        # Read-only status/logout requests must survive captive-portal -> router
        # NAT or Cloudflare egress changes. The HMAC-signed cookie is still
        # bound to voucher + MAC + branch/router; record the IP change only.
        logger.info(
            "public_session_ip_changed path=%s voucher_id=%s branch_id=%s "
            "issued_ip=%s client_ip=%s",
            request.url.path,
            session.get("voucher_id"),
            session.get("branch_id"),
            issued_ip,
            client_ip,
        )


def _verify_router_binding(
    devices, session: dict, *, require: bool = False
) -> int | None:
    router_id = session.get("router_id")
    if router_id is None:
        if require:
            logger.warning(
                "public_session_binding_rejected reason=ROUTER_NOT_BOUND "
                "voucher_id=%s branch_id=%s",
                session.get("voucher_id"),
                session.get("branch_id"),
            )
            raise HTTPException(
                status_code=403,
                detail="Customer session is not bound to a router.",
            )
        return None
    try:
        router_id_int = int(router_id)
    except (TypeError, ValueError) as exc:
        logger.warning(
            "public_session_binding_rejected reason=ROUTER_ID_INVALID "
            "voucher_id=%s branch_id=%s router_id=%r",
            session.get("voucher_id"),
            session.get("branch_id"),
            router_id,
        )
        raise HTTPException(
            status_code=403, detail="Customer session router is invalid."
        ) from exc
    device = devices.get(router_id_int)
    if device is None or int(getattr(device, "branch_id", -1)) != int(
        session.get("branch_id") or 0
    ):
        logger.warning(
            "public_session_binding_rejected reason=ROUTER_MISMATCH "
            "voucher_id=%s branch_id=%s router_id=%s device_branch_id=%s",
            session.get("voucher_id"),
            session.get("branch_id"),
            router_id_int,
            getattr(device, "branch_id", None) if device is not None else None,
        )
        raise HTTPException(
            status_code=403, detail="Customer session router mismatch."
        )
    return router_id_int


def _session_mac(session: dict) -> MacAddress:
    token_mac = str(session.get("mac") or "")
    try:
        return MacAddress(token_mac)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "public_session_binding_rejected reason=MAC_MALFORMED "
            "voucher_id=%s branch_id=%s",
            session.get("voucher_id"),
            session.get("branch_id"),
        )
        raise HTTPException(
            status_code=403, detail="Session is malformed."
        ) from exc


def _require_full_session(session: dict) -> None:
    if customer_token_is_read_only(session):
        logger.warning(
            "public_session_binding_rejected reason=READ_ONLY "
            "voucher_id=%s branch_id=%s",
            session.get("voucher_id"),
            session.get("branch_id"),
        )
        raise HTTPException(
            status_code=403, detail="Customer session is read-only."
        )


def _normalise_voucher_code(value: object) -> str:
    return "".join(ch for ch in str(value or "").upper() if ch.isalnum())


def _voucher_code_value(voucher: object) -> str:
    code = getattr(voucher, "code", None)
    raw = getattr(code, "value", None)
    return str(raw if raw is not None else code or "")


def _voucher_is_active(voucher: object, now: datetime) -> bool:
    status = str(getattr(voucher, "status", "") or "").upper()
    if status not in {VoucherStatus.USED.value, VoucherStatus.IN_USE.value}:
        return False
    expiry = voucher_session_expiry(voucher)
    if expiry is not None and expiry <= now:
        return False
    return True


def _get_voucher_by_id(vouchers, voucher_id: int):  # noqa: ANN201
    getter = getattr(vouchers, "get", None) or getattr(
        vouchers, "get_by_id", None
    )
    return getter(voucher_id) if getter is not None else None


def _voucher_bound_macs(vouchers, voucher: object) -> list[str]:
    macs: list[str] = []
    voucher_id = getattr(voucher, "id", None)
    lister = getattr(vouchers, "list_active_bindings", None)
    if callable(lister) and voucher_id is not None:
        try:
            bindings = lister(int(voucher_id)) or []
        except Exception:  # noqa: BLE001 - legacy/fake repositories
            bindings = []
        for binding in bindings:
            raw = (
                binding.get("mac_address")
                if isinstance(binding, dict)
                else getattr(binding, "mac_address", None)
            )
            value = str(raw or "").strip().upper()
            if value and value not in macs:
                macs.append(value)
    legacy = str(getattr(voucher, "active_mac", "") or "").strip().upper()
    if not macs and legacy:
        macs.append(legacy)
    return macs


def _default_router_id(devices, branch_id: int) -> int | None:
    try:
        items, _ = devices.list(
            branch_id=branch_id,
            status=None,
            search=None,
            offset=0,
            limit=50,
        )
    except Exception:  # noqa: BLE001 - lookup can proceed without router binding
        return None
    if not items:
        return None
    active = [
        item
        for item in items
        if str(getattr(item, "status", "") or "").upper() == "ACTIVE"
    ]
    chosen = (active or list(items))[0]
    device_id = getattr(chosen, "id", None)
    return int(device_id) if device_id is not None else None


def _enforce_lookup_rate_limit(
    request: Request, limiter: RateLimiter, voucher_code: str
) -> None:
    settings = get_settings()
    if not settings.public_rate_limit_enabled:
        return
    result = limiter.consume(
        [
            public_session_ip_key(_client_ip(request)),
            public_session_lookup_key(voucher_code),
        ],
        policy=RateLimitPolicy(
            limit=settings.public_redeem_rate_limit_attempts,
            window_seconds=settings.public_rate_limit_window_seconds,
        ),
        fail_closed=False,
    )
    if not result.allowed:
        raise RateLimitExceeded(
            retry_after=result.retry_after,
            message="Too many attempts. Please try again shortly.",
        )


def _exchange_token_to_session(
    *,
    request: Request,
    response: Response,
    token: str,
    vouchers,
    now: datetime,
) -> dict:
    payload, scope, reason = verify_status_exchange_token(token)
    if payload is None:
        logger.warning(
            "public_session_exchange_rejected reason=%s path=%s client_ip=%s",
            reason,
            request.url.path,
            _client_ip(request),
        )
        raise HTTPException(
            status_code=401, detail="Session token is invalid or expired."
        )
    try:
        voucher_id = int(payload.get("voucher_id") or 0)
    except (TypeError, ValueError):
        voucher_id = 0
    voucher = (
        _get_voucher_by_id(vouchers, voucher_id) if voucher_id > 0 else None
    )
    if voucher is None or not _voucher_is_active(voucher, now):
        logger.warning(
            "public_session_exchange_rejected reason=VOUCHER_INACTIVE "
            "voucher_id=%s branch_id=%s path=%s",
            voucher_id,
            payload.get("branch_id"),
            request.url.path,
        )
        raise HTTPException(
            status_code=401, detail="Session token is no longer active."
        )
    try:
        voucher_branch = int(voucher.branch_id)
        token_branch = int(payload.get("branch_id") or 0)
    except (TypeError, ValueError, AttributeError):
        logger.warning(
            "public_session_exchange_rejected reason=BRANCH_INVALID "
            "voucher_id=%s path=%s",
            voucher_id,
            request.url.path,
        )
        raise HTTPException(status_code=401, detail="Session token is invalid.")
    if token_branch and token_branch != voucher_branch:
        logger.warning(
            "public_session_exchange_rejected reason=BRANCH_MISMATCH "
            "voucher_id=%s token_branch_id=%s voucher_branch_id=%s",
            voucher_id,
            token_branch,
            voucher_branch,
        )
        raise HTTPException(status_code=401, detail="Session token is invalid.")
    token_code = _normalise_voucher_code(payload.get("voucher_code"))
    voucher_code = _normalise_voucher_code(_voucher_code_value(voucher))
    if token_code and voucher_code and token_code != voucher_code:
        logger.warning(
            "public_session_exchange_rejected reason=CODE_MISMATCH "
            "voucher_id=%s",
            voucher_id,
        )
        raise HTTPException(status_code=401, detail="Session token is invalid.")
    active_mac = str(getattr(voucher, "active_mac", "") or "")
    token_mac = str(payload.get("mac") or "")
    allowed_macs = _voucher_bound_macs(vouchers, voucher)
    if token_mac and allowed_macs and token_mac.upper() not in allowed_macs:
        logger.warning(
            "public_session_exchange_rejected reason=MAC_MISMATCH "
            "voucher_id=%s",
            voucher_id,
        )
        raise HTTPException(status_code=401, detail="Session token is invalid.")
    chosen_mac = token_mac or active_mac or (allowed_macs[0] if allowed_macs else "")
    if allowed_macs and chosen_mac.upper() not in allowed_macs:
        chosen_mac = active_mac if active_mac.upper() in allowed_macs else allowed_macs[-1]
    try:
        mac = MacAddress(chosen_mac)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "public_session_exchange_rejected reason=MAC_INVALID "
            "voucher_id=%s",
            voucher_id,
        )
        raise HTTPException(status_code=401, detail="Session token is invalid.") from exc
    ttl = voucher_session_ttl_seconds(
        voucher,
        now=now,
        fallback_seconds=get_settings().resolved_customer_cookie_ttl_seconds,
    )
    if ttl <= 0:
        logger.warning(
            "public_session_exchange_rejected reason=PLAN_EXPIRED "
            "voucher_id=%s",
            voucher_id,
        )
        raise HTTPException(
            status_code=401, detail="Session token is no longer active."
        )
    router_value = payload.get("router_id")
    try:
        router_id = int(router_value) if router_value is not None else None
    except (TypeError, ValueError):
        router_id = None
    cookie_token = issue_customer_token(
        voucher_id=voucher_id,
        mac=mac.value,
        branch_id=voucher_branch,
        router_id=router_id,
        client_ip=_client_ip(request),
        ttl_seconds=ttl,
        scope=scope or "full",
    )
    set_customer_session_cookie(response, cookie_token, max_age=ttl)
    session = verify_customer_token(cookie_token)
    if session is None:
        raise HTTPException(status_code=401, detail="Session token is invalid.")
    return session


def _build_customer_session_response(
    *,
    request: Request,
    session: dict,
    handler: GetCustomerSessionHandler,
    devices,
    limiter: RateLimiter,
    mac_address: str | None = None,
) -> CustomerSessionResponse:
    _enforce_session_identity_rate_limit(limiter, session)
    mac = _session_mac(session)
    if mac_address is not None:
        mac = MacAddress(mac_address)  # 400 when malformed
    _verify_binding(request, session, mac)
    _verify_router_binding(devices, session)
    dto = handler.handle(int(session.get("voucher_id") or 0), mac.value)
    if dto.branch_id is not None and int(session.get("branch_id") or 0) != int(
        dto.branch_id
    ):
        logger.warning(
            "public_session_binding_rejected reason=BRANCH_MISMATCH "
            "voucher_id=%s token_branch_id=%s voucher_branch_id=%s",
            session.get("voucher_id"),
            session.get("branch_id"),
            dto.branch_id,
        )
        raise HTTPException(status_code=403, detail="Session branch mismatch.")
    result = CustomerSessionResponse.model_validate(dto)
    result.read_only = customer_token_is_read_only(session)
    return result


@router.get(
    "/session",
    response_model=CustomerSessionResponse,
    dependencies=[Depends(enforce_session_rate_limit)],
    summary="The customer's current voucher session (plan, usage, remaining)",
)
def customer_session(
    request: Request,
    response: Response,
    mac_address: str | None = Query(default=None, max_length=32),
    token: str | None = Query(default=None, max_length=4096),
    t: str | None = Query(default=None, max_length=4096),
    handler: GetCustomerSessionHandler = Depends(get_customer_session_handler),
    devices=Depends(get_device_repository),
    limiter: RateLimiter = Depends(get_rate_limiter),
    vouchers=Depends(get_voucher_repository),
) -> CustomerSessionResponse:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    cookie_session = verify_customer_token(
        request.cookies.get(CUSTOMER_SESSION_COOKIE)
    )
    if cookie_session is not None:
        session = cookie_session
    else:
        exchange_token = token or t
        if exchange_token:
            session = _exchange_token_to_session(
                request=request,
                response=response,
                token=exchange_token,
                vouchers=vouchers,
                now=utcnow(),
            )
        else:
            session = _require_customer_session(request)
    return _build_customer_session_response(
        request=request,
        session=session,
        handler=handler,
        devices=devices,
        limiter=limiter,
        mac_address=mac_address,
    )


@router.post(
    "/session/exchange",
    response_model=CustomerSessionResponse,
    dependencies=[Depends(enforce_session_rate_limit)],
    summary="Exchange a redirect/SMS status token for a plan-duration session cookie",
)
def exchange_session(
    payload: SessionExchangeRequest,
    request: Request,
    response: Response,
    handler: GetCustomerSessionHandler = Depends(get_customer_session_handler),
    devices=Depends(get_device_repository),
    limiter: RateLimiter = Depends(get_rate_limiter),
    vouchers=Depends(get_voucher_repository),
) -> CustomerSessionResponse:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    session = _exchange_token_to_session(
        request=request,
        response=response,
        token=payload.token,
        vouchers=vouchers,
        now=utcnow(),
    )
    return _build_customer_session_response(
        request=request,
        session=session,
        handler=handler,
        devices=devices,
        limiter=limiter,
    )


@router.post(
    "/session/lookup",
    response_model=CustomerSessionResponse,
    dependencies=[Depends(enforce_session_rate_limit)],
    summary="Restore a session cookie from a valid voucher code",
)
def lookup_session(
    payload: SessionLookupRequest,
    request: Request,
    response: Response,
    handler: GetCustomerSessionHandler = Depends(get_customer_session_handler),
    devices=Depends(get_device_repository),
    limiter: RateLimiter = Depends(get_rate_limiter),
    vouchers=Depends(get_voucher_repository),
) -> CustomerSessionResponse:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    _enforce_lookup_rate_limit(request, limiter, payload.voucher_code)
    try:
        canonical = VoucherCode(payload.voucher_code).value
    except VoucherCodeInvalid as exc:
        raise HTTPException(
            status_code=404,
            detail="Voucher code was not found or is not active.",
        ) from exc
    now = utcnow()
    voucher = vouchers.get_by_code(canonical)
    if voucher is None or not _voucher_is_active(voucher, now):
        logger.warning(
            "public_session_lookup_rejected reason=VOUCHER_INACTIVE "
            "path=%s client_ip=%s",
            request.url.path,
            _client_ip(request),
        )
        raise HTTPException(
            status_code=404,
            detail="Voucher code was not found or is not active.",
        )
    active_mac = str(getattr(voucher, "active_mac", "") or "")
    bound_macs = _voucher_bound_macs(vouchers, voucher)
    lookup_mac = (
        active_mac
        if active_mac and active_mac.upper() in bound_macs
        else (bound_macs[-1] if bound_macs else active_mac)
    )
    try:
        mac = MacAddress(lookup_mac)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "public_session_lookup_rejected reason=MAC_MISSING voucher_id=%s",
            voucher.id,
        )
        raise HTTPException(
            status_code=404,
            detail="Voucher code was not found or is not active.",
        ) from exc
    ttl = voucher_session_ttl_seconds(
        voucher,
        now=now,
        fallback_seconds=get_settings().resolved_customer_cookie_ttl_seconds,
    )
    if ttl <= 0:
        raise HTTPException(
            status_code=404,
            detail="Voucher code was not found or is not active.",
        )
    router_id = _default_router_id(devices, int(voucher.branch_id))
    cookie_token = issue_customer_token(
        voucher_id=int(voucher.id or 0),
        mac=mac.value,
        branch_id=int(voucher.branch_id),
        router_id=router_id,
        client_ip=_client_ip(request),
        ttl_seconds=ttl,
        scope="full",
    )
    set_customer_session_cookie(response, cookie_token, max_age=ttl)
    session = verify_customer_token(cookie_token)
    if session is None:  # pragma: no cover - defensive
        raise HTTPException(status_code=401, detail="Session token is invalid.")
    return _build_customer_session_response(
        request=request,
        session=session,
        handler=handler,
        devices=devices,
        limiter=limiter,
    )


@router.post(
    "/session/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(enforce_session_rate_limit)],
    summary="Disconnect this MAC from the router's active session table",
)
def logout_session(
    request: Request,
    response: Response,
    payload: LogoutRequest | None = None,
    handler: CustomerLogoutHandler = Depends(get_customer_logout_handler),
    devices=Depends(get_device_repository),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> LogoutResponse:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    session = _require_customer_session(request)
    _require_full_session(session)
    _enforce_session_identity_rate_limit(limiter, session)
    cookie_mac = _session_mac(session)
    if payload is not None and payload.mac_address:
        mac = MacAddress(payload.mac_address)
        _verify_binding(request, session, mac)
    else:
        mac = cookie_mac
        _verify_binding(request, session, mac)
    device_id = _verify_router_binding(devices, session, require=True)
    device = devices.get(device_id) if device_id is not None else None
    device_ip = str(getattr(device, "host_ip", "") or "").strip() or None
    client_ip = _client_ip(request)
    audit = {
        "voucher_id": session.get("voucher_id"),
        "mac": mac.value,
        "branch_id": session.get("branch_id"),
        "router_id": device_id,
        "client_ip": client_ip,
    }
    try:
        outcome: CustomerLogoutOutcome = handler.handle(
            CustomerLogoutCommand(
                voucher_id=int(session.get("voucher_id") or 0),
                mac=mac.value,
                branch_id=int(session.get("branch_id") or 0),
                router_id=int(device_id or 0),
                device_ip=device_ip,
            )
        )
    except Exception:
        logger.warning("public_session_logout failed %s", audit, exc_info=True)
        raise
    logger.info(
        "public_session_logout outcome=%s method=%s coa_attempted=%s "
        "coa_ack=%s verified_offline=%s %s",
        "kicked" if outcome.kicked else "not_kicked",
        outcome.method,
        outcome.coa_attempted,
        outcome.coa_acknowledged,
        outcome.verified_offline,
        audit,
    )
    return LogoutResponse(kicked=outcome.kicked)
