"""Response DTOs for the Live Sessions API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.sessions.domain.entities.live_session import (
    LiveSession,
    STATE_LABELS,
)
from app.sessions.domain.services.session_service import (
    RouterError,
    SessionActionResult,
    SessionOverview,
    SessionSummary,
)


@dataclass(frozen=True, slots=True)
class LiveSessionDTO:
    mac: str
    device_id: int
    host_ip: str
    branch_name: str | None
    branch_id: int | None
    ip: str | None
    hostname: str | None
    username: str | None
    comment: str | None
    display_name: str
    connected: str | None
    bytes_in: int
    bytes_out: int
    state: str
    state_label: str
    plan_id: int | None
    plan_name: str | None
    voucher_code: str | None
    expires_at: datetime | None
    can_kick: bool
    duration: int | None
    billing_cycle: str | None
    expiry_days: int | None
    allowance_seconds: int | None
    remaining_seconds: int | None
    total_bytes_in: int
    total_bytes_out: int
    data_used_in: int
    data_used_out: int
    data_used_bytes: int
    data_limit_gb: float | None
    fup_enabled: bool
    fup_throttled: bool

    @classmethod
    def from_entity(cls, session: LiveSession) -> "LiveSessionDTO":
        return cls(
            mac=session.mac,
            device_id=session.device_id,
            host_ip=session.host_ip,
            branch_name=session.branch_name,
            branch_id=session.branch_id,
            ip=session.ip,
            hostname=session.hostname,
            username=session.username,
            comment=session.comment,
            display_name=session.display_name,
            connected=session.connected,
            bytes_in=session.bytes_in,
            bytes_out=session.bytes_out,
            state=session.state,
            state_label=STATE_LABELS.get(session.state, session.state),
            plan_id=session.plan_id,
            plan_name=session.plan_name,
            voucher_code=session.voucher_code,
            expires_at=session.expires_at,
            can_kick=session.can_kick,
            duration=session.duration,
            billing_cycle=session.billing_cycle,
            expiry_days=session.expiry_days,
            allowance_seconds=session.allowance_seconds,
            remaining_seconds=session.remaining_seconds,
            total_bytes_in=session.total_bytes_in,
            total_bytes_out=session.total_bytes_out,
            data_used_in=session.data_used_in,
            data_used_out=session.data_used_out,
            data_used_bytes=session.data_used_bytes,
            data_limit_gb=session.data_limit_gb,
            fup_enabled=session.fup_applied,
            fup_throttled=session.fup_throttled,
        )


@dataclass(frozen=True, slots=True)
class SessionSummaryDTO:
    total_online: int
    active: int
    idle: int
    no_login: int
    bypassed: int
    banned: int
    overloaded_routers: int

    @classmethod
    def from_summary(cls, summary: SessionSummary) -> "SessionSummaryDTO":
        return cls(
            total_online=summary.total_online,
            active=summary.active,
            idle=summary.idle,
            no_login=summary.no_login,
            bypassed=summary.bypassed,
            banned=summary.banned,
            overloaded_routers=summary.overloaded_routers,
        )


@dataclass(frozen=True, slots=True)
class RouterErrorDTO:
    device_id: int
    host_ip: str
    message: str

    @classmethod
    def from_error(cls, error: RouterError) -> "RouterErrorDTO":
        return cls(
            device_id=error.device_id,
            host_ip=error.host_ip,
            message=error.message,
        )


@dataclass(frozen=True, slots=True)
class LiveSessionsDTO:
    summary: SessionSummaryDTO
    sessions: list[LiveSessionDTO]
    errors: list[RouterErrorDTO]
    fetched_at: datetime

    @classmethod
    def from_overview(cls, overview: SessionOverview) -> "LiveSessionsDTO":
        return cls(
            summary=SessionSummaryDTO.from_summary(overview.summary),
            sessions=[
                LiveSessionDTO.from_entity(session)
                for session in overview.sessions
            ],
            errors=[
                RouterErrorDTO.from_error(error) for error in overview.errors
            ],
            fetched_at=overview.fetched_at,
        )


@dataclass(frozen=True, slots=True)
class SessionActionDTO:
    action: str
    mac: str
    device_id: int
    host_ip: str
    state: str
    message: str
    kicked: bool
    radius_rows_deleted: int

    @classmethod
    def from_result(cls, result: SessionActionResult) -> "SessionActionDTO":
        return cls(
            action=result.action,
            mac=result.mac,
            device_id=result.device_id,
            host_ip=result.host_ip,
            state=result.state,
            message=result.message,
            kicked=result.kicked,
            radius_rows_deleted=result.radius_rows_deleted,
        )
