"""Application DTOs for the RADIUS context."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.radius.domain.entities.radius_config import RadiusConfig


@dataclass(frozen=True, slots=True)
class RadiusConfigDTO:
    id: int
    name: str
    server_ip: str
    secret: str
    auth_port: int
    acct_port: int
    is_default: bool
    status: str
    has_secret: bool
    last_checked: datetime | None
    created_at: datetime | None
    updated_at: datetime | None

    @classmethod
    def from_entity(cls, config: RadiusConfig) -> "RadiusConfigDTO":
        if config.id is None:
            raise ValueError("Configuration must be persisted before it is returned.")
        return cls(
            id=config.id,
            name=config.name,
            server_ip=config.server_ip,
            secret=config.secret,
            auth_port=config.auth_port,
            acct_port=config.acct_port,
            is_default=config.is_default,
            status=config.status,
            has_secret=config.has_secret,
            last_checked=config.last_checked,
            created_at=config.created_at,
            updated_at=config.updated_at,
        )


@dataclass(frozen=True, slots=True)
class RadiusApplyTargetDTO:
    device_id: int
    host_ip: str
    ok: bool
    error: str | None


@dataclass(frozen=True, slots=True)
class RadiusApplyResultDTO:
    config_id: int
    name: str
    server_ip: str
    applied: int
    results: list[RadiusApplyTargetDTO]


@dataclass(frozen=True, slots=True)
class RadiusHealthProbeDTO:
    config_id: int
    name: str
    server_ip: str
    reachable: bool
    status: str
    detail: str
    checked_at: datetime


@dataclass(frozen=True, slots=True)
class RadiusHealthSummaryDTO:
    checked: int
    active: int
    unreachable: int
    results: list[RadiusHealthProbeDTO]
