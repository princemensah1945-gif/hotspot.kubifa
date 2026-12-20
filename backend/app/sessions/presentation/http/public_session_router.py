"""Customer session endpoints, mounted at `/api/v1/public`.

    GET  /public/session?mac_address=AA:BB:...   what am I paying for?
    POST /public/session/logout                  disconnect me

Both are unauthenticated: the caller only proves knowledge of the MAC address the
router forwarded (`?mac=` on the portal URL), and the data returned is the
customer's own voucher snapshot. Logout reuses the admin kick use case, so the
session is removed from `/ip/hotspot/active` exactly like the dashboard does.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.sessions.application.commands.kick_session import KickSessionCommand
from app.sessions.application.queries.customer_session import (
    GetCustomerSessionHandler,
)
from app.sessions.infrastructure.persistence.sqlalchemy.customer_session_repo import (
    SqlAlchemyCustomerSessionReader,
)
from app.sessions.presentation.http.session_router import (
    KickSessionHandler,
    get_kick_handler,
)
from app.vouchers.domain.value_objects.mac_address import MacAddress

router = APIRouter(prefix="/public", tags=["public-session"])


# ------------------------------------------------------------ composition ---
def get_customer_session_handler() -> GetCustomerSessionHandler:
    return GetCustomerSessionHandler(reader=SqlAlchemyCustomerSessionReader())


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


class LogoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    mac_address: str = Field(min_length=1, max_length=32)


class LogoutResponse(BaseModel):
    kicked: bool


# ----------------------------------------------------------------- routes ---
@router.get(
    "/session",
    response_model=CustomerSessionResponse,
    summary="The customer's current voucher session (plan, usage, remaining)",
)
def customer_session(
    mac_address: str = Query(min_length=1, max_length=32),
    handler: GetCustomerSessionHandler = Depends(get_customer_session_handler),
) -> CustomerSessionResponse:
    mac = MacAddress(mac_address)  # 400 when malformed
    return CustomerSessionResponse.model_validate(handler.handle(mac.value))


@router.post(
    "/session/logout",
    response_model=LogoutResponse,
    summary="Disconnect this MAC from the router's active session table",
)
def logout_session(
    payload: LogoutRequest,
    handler: KickSessionHandler = Depends(get_kick_handler),
) -> LogoutResponse:
    mac = MacAddress(payload.mac_address)
    result = handler.handle(KickSessionCommand(mac=mac.value))
    return LogoutResponse(kicked=result.kicked)
