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

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.admin.controller import get_rate_limiter
from app.core.config import get_settings
from app.devices.presentation.http.infrastructure_router import (
    get_adapter_factory,
    get_device_repository,
)
from app.sessions.application.commands.kick_session import KickSessionCommand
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
    verify_customer_token,
)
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
            limit=settings.public_session_rate_limit_attempts,
            window_seconds=settings.public_rate_limit_window_seconds,
        ),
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


class LogoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    mac_address: str = Field(min_length=1, max_length=32)


class LogoutResponse(BaseModel):
    kicked: bool


# ----------------------------------------------------------------- routes ---
def _require_customer_session(request: Request) -> dict:
    session = verify_customer_token(
        request.cookies.get(CUSTOMER_SESSION_COOKIE)
    )
    if session is None:
        raise HTTPException(status_code=401, detail="Customer session required.")
    return session


def _verify_binding(request: Request, session: dict, mac: MacAddress) -> None:
    if str(session.get("mac") or "").upper() != str(mac).upper():
        raise HTTPException(status_code=403, detail="Session MAC mismatch.")
    issued_ip = session.get("ip")
    client_ip = _client_ip(request)
    if issued_ip and client_ip and str(issued_ip) != str(client_ip):
        raise HTTPException(status_code=403, detail="Session IP mismatch.")


def _verify_router_binding(
    devices, session: dict, *, require: bool = False
) -> int | None:
    router_id = session.get("router_id")
    if router_id is None:
        if require:
            raise HTTPException(
                status_code=403,
                detail="Customer session is not bound to a router.",
            )
        return None
    try:
        router_id_int = int(router_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=403, detail="Customer session router is invalid."
        ) from exc
    device = devices.get(router_id_int)
    if device is None or int(getattr(device, "branch_id", -1)) != int(
        session.get("branch_id") or 0
    ):
        raise HTTPException(
            status_code=403, detail="Customer session router mismatch."
        )
    return router_id_int


@router.get(
    "/session",
    response_model=CustomerSessionResponse,
    dependencies=[Depends(enforce_session_rate_limit)],
    summary="The customer's current voucher session (plan, usage, remaining)",
)
def customer_session(
    request: Request,
    mac_address: str | None = Query(default=None, max_length=32),
    handler: GetCustomerSessionHandler = Depends(get_customer_session_handler),
    devices=Depends(get_device_repository),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> CustomerSessionResponse:
    session = _require_customer_session(request)
    _enforce_session_identity_rate_limit(limiter, session)
    token_mac = str(session.get("mac") or "")
    if mac_address is not None:
        mac = MacAddress(mac_address)  # 400 when malformed
        _verify_binding(request, session, mac)
    else:
        try:
            mac = MacAddress(token_mac)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=403, detail="Session is malformed."
            ) from exc
        _verify_binding(request, session, mac)
    _verify_router_binding(devices, session)

    dto = handler.handle(int(session.get("voucher_id") or 0), mac.value)
    if dto.branch_id is not None and int(session.get("branch_id") or 0) != int(
        dto.branch_id
    ):
        raise HTTPException(status_code=403, detail="Session branch mismatch.")
    return CustomerSessionResponse.model_validate(dto)


@router.post(
    "/session/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(enforce_session_rate_limit)],
    summary="Disconnect this MAC from the router's active session table",
)
def logout_session(
    payload: LogoutRequest,
    request: Request,
    handler: KickSessionHandler = Depends(get_kick_handler),
    devices=Depends(get_device_repository),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> LogoutResponse:
    session = _require_customer_session(request)
    _enforce_session_identity_rate_limit(limiter, session)
    mac = MacAddress(payload.mac_address)
    _verify_binding(request, session, mac)
    device_id = _verify_router_binding(devices, session, require=True)
    client_ip = _client_ip(request)
    audit = {
        "voucher_id": session.get("voucher_id"),
        "mac": mac.value,
        "branch_id": session.get("branch_id"),
        "router_id": device_id,
        "client_ip": client_ip,
    }
    try:
        result = handler.handle(
            KickSessionCommand(mac=mac.value, device_id=device_id)
        )
    except Exception:
        logger.warning("public_session_logout failed %s", audit, exc_info=True)
        raise
    logger.info(
        "public_session_logout outcome=%s %s",
        "kicked" if result.kicked else "not_kicked",
        audit,
    )
    return LogoutResponse(kicked=result.kicked)
