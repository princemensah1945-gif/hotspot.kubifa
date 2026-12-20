"""Alerts & Incidents HTTP layer, mounted at `/api/v1/alerts`.

    GET  /alerts                 list + dashboard card counts
    POST /alerts/{id}/ack        ACTIVE/SNOOZED -> ACKNOWLEDGED
    POST /alerts/{id}/snooze     suppress for N minutes
    POST /alerts/{id}/resolve    close the incident

Alert creation happens inside Celery tasks (device ping / HTML comparison);
admins only triage the incidents.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.alerts.application.commands.acknowledge_alert import (
    AcknowledgeAlertCommand,
    AcknowledgeAlertHandler,
)
from app.alerts.application.commands.resolve_alert import (
    ResolveAlertCommand,
    ResolveAlertHandler,
)
from app.alerts.application.commands.snooze_alert import (
    SnoozeAlertCommand,
    SnoozeAlertHandler,
)
from app.alerts.application.queries.list_alerts import (
    ListAlertsHandler,
    ListAlertsQuery,
)
from app.alerts.domain.repositories.alert_repository import AlertRepository
from app.alerts.domain.services.alert_service import AlertService
from app.alerts.infrastructure.persistence.sqlalchemy.alert_repo import (
    SqlAlchemyAlertRepository,
)
from app.core.config import get_settings
from app.shared.persistence.dependencies import get_db
from app.sms.domain.ports.sms_port import SmsPort
from app.sms.infrastructure.smsonlinegh_adapter import SmsOnlineGhAdapter

router = APIRouter(prefix="/alerts", tags=["alerts"])

SeverityName = Literal["CRITICAL", "WARNING", "INFO"]
StatusName = Literal["ACTIVE", "ACKNOWLEDGED", "SNOOZED", "RESOLVED"]


# ------------------------------------------------------------ composition ---
def get_alert_repository(session: Session = Depends(get_db)) -> AlertRepository:
    return SqlAlchemyAlertRepository(session)


def get_sms_port() -> SmsPort:
    return SmsOnlineGhAdapter.from_settings(get_settings())


def get_alert_service(
    repository: AlertRepository = Depends(get_alert_repository),
    sms: SmsPort = Depends(get_sms_port),
) -> AlertService:
    settings = get_settings()
    return AlertService(
        repository=repository,
        sms=sms,
        notify_phone=settings.admin_seed_phone,
    )


def get_list_handler(
    service: AlertService = Depends(get_alert_service),
) -> ListAlertsHandler:
    return ListAlertsHandler(service)


def get_ack_handler(
    service: AlertService = Depends(get_alert_service),
) -> AcknowledgeAlertHandler:
    return AcknowledgeAlertHandler(service)


def get_snooze_handler(
    service: AlertService = Depends(get_alert_service),
) -> SnoozeAlertHandler:
    return SnoozeAlertHandler(service)


def get_resolve_handler(
    service: AlertService = Depends(get_alert_service),
) -> ResolveAlertHandler:
    return ResolveAlertHandler(service)


# ---------------------------------------------------------------- schemas ---
class AlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    severity: str
    source: str
    message: str
    status: str
    branch_id: int | None = None
    device_id: int | None = None
    dedup_key: str | None = None
    source_kind: str
    created_at: datetime | None = None
    updated_at: datetime | None = None
    acknowledged_at: datetime | None = None
    snoozed_until: datetime | None = None
    resolved_at: datetime | None = None
    last_seen_at: datetime | None = None


class AlertSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    critical: int
    warning: int
    info: int
    resolved_today: int


class AlertListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[AlertResponse]
    total: int
    page: int
    page_size: int
    summary: AlertSummaryResponse


class SnoozeRequest(BaseModel):
    duration_minutes: int = Field(default=60, ge=1, le=10080)


# ----------------------------------------------------------------- routes ---
@router.get(
    "",
    response_model=AlertListResponse,
    dependencies=[Depends(get_current_admin)],
    summary="List incidents with the dashboard card counts",
)
def list_alerts(
    severity: SeverityName | None = Query(default=None),
    source: str | None = Query(default=None, max_length=64),
    status: StatusName | None = Query(default=None),
    range_: str = Query(
        default="all",
        alias="range",
        pattern="^(today|7d|30d|all)$",
        description="Created-at window: today | 7d | 30d | all",
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    handler: ListAlertsHandler = Depends(get_list_handler),
) -> AlertListResponse:
    result = handler.handle(
        ListAlertsQuery(
            severity=severity,
            source=source,
            status=status,
            range=range_,
            page=page,
            page_size=page_size,
        )
    )
    return AlertListResponse.model_validate(result)


@router.post(
    "/{alert_id}/ack",
    response_model=AlertResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Acknowledge an incident",
)
def acknowledge_alert(
    alert_id: int,
    handler: AcknowledgeAlertHandler = Depends(get_ack_handler),
) -> AlertResponse:
    return AlertResponse.model_validate(
        handler.handle(AcknowledgeAlertCommand(alert_id=alert_id))
    )


@router.post(
    "/{alert_id}/snooze",
    response_model=AlertResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Snooze an incident for a number of minutes",
)
def snooze_alert(
    alert_id: int,
    payload: SnoozeRequest,
    handler: SnoozeAlertHandler = Depends(get_snooze_handler),
) -> AlertResponse:
    return AlertResponse.model_validate(
        handler.handle(
            SnoozeAlertCommand(
                alert_id=alert_id, duration_minutes=payload.duration_minutes
            )
        )
    )


@router.post(
    "/{alert_id}/resolve",
    response_model=AlertResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Resolve an incident",
)
def resolve_alert(
    alert_id: int,
    handler: ResolveAlertHandler = Depends(get_resolve_handler),
) -> AlertResponse:
    return AlertResponse.model_validate(
        handler.handle(ResolveAlertCommand(alert_id=alert_id))
    )
