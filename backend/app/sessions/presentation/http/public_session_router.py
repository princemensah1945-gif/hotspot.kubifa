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
    verify_customer_token,
)
from app.vouchers.infrastructure.network.coa_sender import PyradCoaSender
from app.vouchers.presentation.http.voucher_router import get_voucher_repository
from app.shared.rate_limiter import (
    RateLimiter,
    RateLimitExceeded,
    RateLimitPolicy,
    public_session_identity_key,
    public_session_ip_key,
    resolve_client_ip,
)
from app.vouchers.domain.value_objects.mac_address import MacAddress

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
) -> CustomerLogoutHandler:
    return CustomerLogoutHandler(
        vouchers=vouchers,
        coa_sender=coa_sender,
        live_reader=live_reader,
        kick_handler=kick_handler,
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


class LogoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Optional: when omitted the MAC is derived from the signed cookie.
    mac_address: str | None = Field(default=None, min_length=1, max_length=32)


class LogoutResponse(BaseModel):
    kicked: bool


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
    handler: GetCustomerSessionHandler = Depends(get_customer_session_handler),
    devices=Depends(get_device_repository),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> CustomerSessionResponse:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    session = _require_customer_session(request)
    _enforce_session_identity_rate_limit(limiter, session)
    mac = _session_mac(session)
    if mac_address is not None:
        mac = MacAddress(mac_address)  # 400 when malformed
        _verify_binding(request, session, mac)
    else:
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
    return CustomerSessionResponse.model_validate(dto)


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
