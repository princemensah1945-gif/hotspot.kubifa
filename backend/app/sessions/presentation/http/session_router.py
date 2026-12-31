"""Live Sessions HTTP layer, mounted at `/api/v1/sessions`.

    GET  /sessions                       aggregate every ACTIVE router
    POST /sessions/{mac}/kickout         disconnect the live hotspot login
    POST /sessions/{mac}/reset           clear RADIUS credentials + disconnect
    POST /sessions/{mac}/bypass          ip-binding type=bypassed
    POST /sessions/{mac}/ban             ip-binding type=blocked + disconnect

Actions are authoritative: the router performs them and the backend re-reads
the router before returning success. `device_id` is optional and only needed to
disambiguate a MAC that appears on more than one router.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.core.config import get_settings
from app.dashboard.application.cache import invalidate_dashboard_health_cache
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.services.device_status_writer import DeviceStatusWriter
from app.devices.infrastructure.network.mikrotik_adapter import MikroTikAdapterFactory
from app.devices.infrastructure.network.reachability_factory import (
    ReachabilityAwareFactory,
)
from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
    SqlAlchemyDeviceRepository,
)
from app.devices.infrastructure.persistence.sqlalchemy.reachability_repo import (
    SqlAlchemyReachabilityRepository,
)
from app.sessions.application.commands.ban_session import (
    BanSessionCommand,
    BanSessionHandler,
)
from app.sessions.application.commands.bypass_session import (
    BypassSessionCommand,
    BypassSessionHandler,
)
from app.sessions.application.commands.kick_session import (
    KickSessionCommand,
    KickSessionHandler,
)
from app.sessions.application.commands.reset_session import (
    ResetSessionCommand,
    ResetSessionHandler,
)
from app.sessions.application.queries.list_live_sessions import (
    ListLiveSessionsHandler,
)
from app.sessions.domain.repositories.session_repository import SessionRepository
from app.sessions.domain.services.session_service import SessionService
from app.sessions.infrastructure.network.mikrotik_session_adapter import (
    MikroTikSessionAdapterFactory,
)
from app.sessions.infrastructure.persistence.sqlalchemy.session_repo import (
    SqlAlchemySessionRepository,
)
from app.shared.persistence.dependencies import get_db

router = APIRouter(prefix="/sessions", tags=["sessions"])


# ------------------------------------------------------------ composition ---
def get_device_repository(session: Session = Depends(get_db)) -> DeviceRepository:
    return SqlAlchemyDeviceRepository(session)


def get_session_repository(
    session: Session = Depends(get_db),
) -> SessionRepository:
    return SqlAlchemySessionRepository(session)


def get_session_adapter_factory() -> MikroTikSessionAdapterFactory:
    """Reachability-aware factory, so session reads keep device status honest."""
    inner = ReachabilityAwareFactory(
        MikroTikAdapterFactory.from_settings(get_settings()),
        DeviceStatusWriter(
            reachability=SqlAlchemyReachabilityRepository(),
            on_change=lambda _device_id: invalidate_dashboard_health_cache(),
        ),
    )
    return MikroTikSessionAdapterFactory(inner)


def get_session_service(
    devices: DeviceRepository = Depends(get_device_repository),
    vouchers: SessionRepository = Depends(get_session_repository),
    adapters: MikroTikSessionAdapterFactory = Depends(get_session_adapter_factory),
) -> SessionService:
    return SessionService(
        devices=devices,
        vouchers=vouchers,
        adapters=adapters,
        max_idle_seconds=get_settings().live_session_max_idle_seconds,
    )


def get_list_handler(
    service: SessionService = Depends(get_session_service),
) -> ListLiveSessionsHandler:
    return ListLiveSessionsHandler(service)


def get_kick_handler(
    service: SessionService = Depends(get_session_service),
) -> KickSessionHandler:
    return KickSessionHandler(service)


def get_reset_handler(
    service: SessionService = Depends(get_session_service),
) -> ResetSessionHandler:
    return ResetSessionHandler(service)


def get_bypass_handler(
    service: SessionService = Depends(get_session_service),
) -> BypassSessionHandler:
    return BypassSessionHandler(service)


def get_ban_handler(
    service: SessionService = Depends(get_session_service),
) -> BanSessionHandler:
    return BanSessionHandler(service)


# ---------------------------------------------------------------- schemas ---
class LiveSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    mac: str
    device_id: int
    host_ip: str
    branch_name: str | None = None
    ip: str | None = None
    hostname: str | None = None
    username: str | None = None
    comment: str | None = None
    display_name: str
    connected: str | None = None
    bytes_in: int
    bytes_out: int
    state: str
    state_label: str
    plan_id: int | None = None
    plan_name: str | None = None
    voucher_code: str | None = None
    expires_at: datetime | None = None
    can_kick: bool
    duration: int | None = None
    billing_cycle: str | None = None
    expiry_days: int | None = None
    allowance_seconds: int | None = None
    remaining_seconds: int | None = None
    total_bytes_in: int = 0
    total_bytes_out: int = 0
    data_used_in: int = 0
    data_used_out: int = 0
    data_used_bytes: int = 0
    data_limit_gb: float | None = None
    fup_enabled: bool = False
    fup_throttled: bool = False


class SessionSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total_online: int
    active: int
    idle: int
    no_login: int
    bypassed: int
    banned: int
    overloaded_routers: int


class RouterErrorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: int
    host_ip: str
    message: str


class LiveSessionsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    summary: SessionSummaryResponse
    sessions: list[LiveSessionResponse]
    errors: list[RouterErrorResponse]
    fetched_at: datetime


class SessionActionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    action: str
    mac: str
    device_id: int
    host_ip: str
    state: str
    message: str
    kicked: bool
    radius_rows_deleted: int


# ----------------------------------------------------------------- routes ---
@router.get(
    "",
    response_model=LiveSessionsResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Live sessions from every ACTIVE router",
)
def list_live_sessions(
    handler: ListLiveSessionsHandler = Depends(get_list_handler),
) -> LiveSessionsResponse:
    return LiveSessionsResponse.model_validate(handler.handle())


@router.post(
    "/{mac}/kickout",
    response_model=SessionActionResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Disconnect a live hotspot session",
)
def kick_session(
    mac: str,
    device_id: int | None = Query(default=None, ge=1),
    handler: KickSessionHandler = Depends(get_kick_handler),
) -> SessionActionResponse:
    return SessionActionResponse.model_validate(
        handler.handle(KickSessionCommand(mac=mac, device_id=device_id))
    )


@router.post(
    "/{mac}/reset",
    response_model=SessionActionResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Clear RADIUS credentials and disconnect the device",
)
def reset_session(
    mac: str,
    device_id: int | None = Query(default=None, ge=1),
    handler: ResetSessionHandler = Depends(get_reset_handler),
) -> SessionActionResponse:
    return SessionActionResponse.model_validate(
        handler.handle(ResetSessionCommand(mac=mac, device_id=device_id))
    )


@router.post(
    "/{mac}/bypass",
    response_model=SessionActionResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Bypass hotspot login for a device (ip-binding)",
)
def bypass_session(
    mac: str,
    device_id: int | None = Query(default=None, ge=1),
    handler: BypassSessionHandler = Depends(get_bypass_handler),
) -> SessionActionResponse:
    return SessionActionResponse.model_validate(
        handler.handle(BypassSessionCommand(mac=mac, device_id=device_id))
    )


@router.post(
    "/{mac}/ban",
    response_model=SessionActionResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Block a device and disconnect it (ip-binding)",
)
def ban_session(
    mac: str,
    device_id: int | None = Query(default=None, ge=1),
    handler: BanSessionHandler = Depends(get_ban_handler),
) -> SessionActionResponse:
    return SessionActionResponse.model_validate(
        handler.handle(BanSessionCommand(mac=mac, device_id=device_id))
    )
