"""Read-only Schedules & Logs admin endpoints, mounted at `/api/v1/schedules`."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.admin.models import AdminUser
from app.celery.celery import celery
from app.core.config import get_settings
from app.schedules.application.queries.get_schedules_overview import (
    GetSchedulesOverviewHandler,
)
from app.schedules.application.schedule_catalog import (
    build_schedule_catalog,
    supports_force_run,
)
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
    supports_force: bool = False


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


class RunScheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    task_name: str = Field(min_length=1, max_length=128)
    force: bool = False


class RunScheduleResponse(BaseModel):
    status: str = "queued"
    task_name: str
    task_id: str
    queue: str
    force: bool = False
    message: str


def _schedule_catalog() -> list:
    conf = celery.conf
    routes = conf.task_routes if isinstance(conf.task_routes, dict) else {}
    return build_schedule_catalog(
        dict(conf.beat_schedule or {}),
        task_routes=routes,
        default_queue=conf.task_default_queue,
    )


def _queue_scheduled_task(
    task_name: str,
    admin: AdminUser,
    *,
    force: bool = False,
) -> RunScheduleResponse:
    definition = next(
        (
            item
            for item in _schedule_catalog()
            if item.task_name == task_name
        ),
        None,
    )
    if definition is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unknown scheduled task.",
        )
    headers = {"triggered_by": "admin"}
    admin_id = getattr(admin, "id", None)
    if admin_id is not None:
        headers["triggered_by_admin_id"] = str(admin_id)
    task_kwargs: dict[str, object] = {}
    if force and supports_force_run(task_name):
        if task_name == "vouchers.purge_expired":
            task_kwargs = {"cutoff_days": 0, "void_cutoff_days": 0}
        elif task_name in (
            "alerts.purge_incident_log",
            "schedules.purge_task_run_logs",
        ):
            task_kwargs = {"days": 0}
    send_kwargs: dict[str, object] = {
        "queue": definition.queue or None,
        "headers": headers,
    }
    if task_kwargs:
        send_kwargs["kwargs"] = task_kwargs
    try:
        result = celery.send_task(task_name, **send_kwargs)
    except Exception as exc:  # noqa: BLE001 - broker unavailable
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not queue the scheduled task.",
        ) from exc
    task_id = str(getattr(result, "id", "") or "")
    return RunScheduleResponse(
        task_name=task_name,
        task_id=task_id,
        queue=definition.queue,
        force=bool(force and supports_force_run(task_name)),
        message=(
            f"{task_name} queued for forced execution (retention override)."
            if force and supports_force_run(task_name)
            else f"{task_name} queued for immediate execution."
        ),
    )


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
    catalog = _schedule_catalog()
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


@router.post(
    "/run",
    response_model=RunScheduleResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue one static schedule to run immediately",
)
def run_schedule(
    payload: RunScheduleRequest,
    admin: AdminUser = Depends(get_current_admin),
) -> RunScheduleResponse:
    return _queue_scheduled_task(
        payload.task_name, admin, force=payload.force
    )


@router.post(
    "/{task_name}/run",
    response_model=RunScheduleResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue one static schedule to run immediately",
)
def run_schedule_by_path(
    task_name: str,
    force: bool = Query(default=False),
    admin: AdminUser = Depends(get_current_admin),
) -> RunScheduleResponse:
    return _queue_scheduled_task(task_name, admin, force=force)
