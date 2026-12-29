"""Read-only Schedules & Logs admin endpoints, mounted at `/api/v1/schedules`."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.celery.celery import celery
from app.core.config import get_settings
from app.schedules.application.queries.get_schedules_overview import (
    GetSchedulesOverviewHandler,
)
from app.schedules.application.schedule_catalog import build_schedule_catalog
from app.schedules.infrastructure.persistence.sqlalchemy.task_run_repo import (
    SqlAlchemyTaskRunLogRepository,
)
from app.shared.persistence.dependencies import get_db

router = APIRouter(prefix="/schedules", tags=["schedules"])

RunStatusName = Literal["STARTED", "SUCCESS", "FAILURE"]
ScheduleStatusName = Literal["STARTED", "SUCCESS", "FAILURE", "NEVER"]


class NightlyPurgeKpiResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task_name: str
    status: ScheduleStatusName
    started_at: datetime | None
    duration_ms: int | None


class SchedulesKpiResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    static_schedules: int
    running_now: int
    failed_24h: int
    last_nightly_purge: NightlyPurgeKpiResponse


class StaticScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task_name: str
    description: str
    cadence: str
    queue: str
    last_run_at: datetime | None
    duration_ms: int | None
    status: ScheduleStatusName
    safe_summary_or_error: str | None


class TaskExecutionEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task_id: str
    task_name: str
    queue: str | None
    status: RunStatusName
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    safe_summary: str | None
    error_type: str | None
    error_message: str | None
    triggered_by: str


class SchedulesOverviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kpis: SchedulesKpiResponse
    schedules: list[StaticScheduleResponse]
    stream: list[TaskExecutionEventResponse]


@router.get(
    "/overview",
    response_model=SchedulesOverviewResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Read-only static schedules, KPIs and recent task executions",
)
def get_schedules_overview(
    limit: int = Query(default=50, ge=1, le=200),
    status: RunStatusName | None = Query(default=None),
    task_name: str | None = Query(default=None, max_length=128),
    session: Session = Depends(get_db),
) -> SchedulesOverviewResponse:
    settings = get_settings()
    conf = celery.conf
    routes = conf.task_routes if isinstance(conf.task_routes, dict) else {}
    catalog = build_schedule_catalog(
        dict(conf.beat_schedule or {}),
        task_routes=routes,
        default_queue=conf.task_default_queue,
    )
    handler = GetSchedulesOverviewHandler(
        SqlAlchemyTaskRunLogRepository(session),
        catalog,
        stale_seconds=settings.task_run_stale_seconds,
    )
    result = handler.handle(
        stream_limit=limit,
        stream_status=status,
        stream_task_name=task_name,
    )
    return SchedulesOverviewResponse.model_validate(result)
