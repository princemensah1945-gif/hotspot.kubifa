"""Response DTOs for the Alerts API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.alerts.domain.entities.alert import Alert


@dataclass(frozen=True, slots=True)
class AlertDTO:
    id: int
    severity: str
    source: str
    message: str
    status: str
    branch_id: int | None
    device_id: int | None
    dedup_key: str | None
    source_kind: str
    created_at: datetime | None
    updated_at: datetime | None
    acknowledged_at: datetime | None
    snoozed_until: datetime | None
    resolved_at: datetime | None
    last_seen_at: datetime | None

    @classmethod
    def from_entity(cls, alert: Alert) -> "AlertDTO":
        if alert.id is None:
            raise ValueError("Alert must be persisted before it can be returned.")
        return cls(
            id=alert.id,
            severity=alert.severity,
            source=alert.source,
            message=alert.message,
            status=alert.status,
            branch_id=alert.branch_id,
            device_id=alert.device_id,
            dedup_key=alert.dedup_key,
            source_kind=alert.source_kind,
            created_at=alert.created_at,
            updated_at=alert.updated_at,
            acknowledged_at=alert.acknowledged_at,
            snoozed_until=alert.snoozed_until,
            resolved_at=alert.resolved_at,
            last_seen_at=alert.last_seen_at,
        )


@dataclass(frozen=True, slots=True)
class AlertSummaryDTO:
    critical: int
    warning: int
    info: int
    resolved_today: int


@dataclass(frozen=True, slots=True)
class AlertPageDTO:
    items: list[AlertDTO]
    total: int
    page: int
    page_size: int
    summary: AlertSummaryDTO
