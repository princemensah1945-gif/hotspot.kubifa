"""Read-only overview query backing the Schedules & Logs admin page."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from app.schedules.application.schedule_catalog import (
    ScheduleDefinition,
    supports_force_run,
)
from app.schedules.application.task_run_sanitizer import format_summary
from app.schedules.domain.entities.task_run import (
    STATUS_FAILURE,
    STATUS_STARTED,
    STATUS_SUCCESS,
    TaskRun,
)
from app.shared.clock import utcnow

NEVER = "NEVER"
NIGHTLY_PURGE_TASK = "vouchers.purge_expired"
STALE_ERROR_TYPE = "StaleTask"
STALE_ERROR_MESSAGE = "Task did not finish within the stale threshold."


def normalize_run(
    run: TaskRun,
    *,
    now: datetime,
    stale_seconds: int,
) -> TaskRun:
    """Treat a STARTED row older than the stale threshold as failed."""

    cutoff = now - timedelta(seconds=max(1, int(stale_seconds)))
    if run.status == STATUS_STARTED and run.started_at < cutoff:
        return replace(
            run,
            status=STATUS_FAILURE,
            error_type=run.error_type or STALE_ERROR_TYPE,
            error_message=run.error_message or STALE_ERROR_MESSAGE,
        )
    return run


def _safe_summary_or_error(run: TaskRun) -> str | None:
    if run.status == STATUS_FAILURE:
        return run.error_message or run.error_type or "Task failed."
    if run.status == STATUS_SUCCESS:
        return format_summary(run.task_name, run.summary_json)
    return None


class GetSchedulesOverviewHandler:
    """Compose KPIs, static schedule rows, and recent execution stream."""

    def __init__(
        self,
        repository: Any,
        catalog: list[ScheduleDefinition],
        *,
        clock: Callable[[], datetime] = utcnow,
        stale_seconds: int = 600,
    ) -> None:
        self._repository = repository
        self._catalog = catalog
        self._clock = clock
        self._stale_seconds = max(1, int(stale_seconds))

    def handle(
        self,
        *,
        stream_limit: int = 50,
        stream_status: str | None = None,
        stream_task_name: str | None = None,
    ) -> dict[str, Any]:
        now = self._clock()
        task_names = [definition.task_name for definition in self._catalog]
        latest_by_task = self._repository.latest_by_task(task_names)
        latest_purge_raw = self._repository.latest_for_task(NIGHTLY_PURGE_TASK)
        stale_cutoff = now - timedelta(seconds=self._stale_seconds)

        running_now = self._repository.count_running(stale_cutoff=stale_cutoff)
        failed_24h = self._repository.count_failed_since(
            now - timedelta(hours=24)
        )

        schedules: list[dict[str, Any]] = []
        for definition in self._catalog:
            raw_run = latest_by_task.get(definition.task_name)
            run = (
                normalize_run(
                    raw_run,
                    now=now,
                    stale_seconds=self._stale_seconds,
                )
                if raw_run is not None
                else None
            )
            schedules.append(
                {
                    "task_name": definition.task_name,
                    "description": definition.description,
                    "cadence": definition.cadence,
                    "queue": definition.queue,
                    "last_run_at": run.started_at if run else None,
                    "duration_ms": run.duration_ms if run else None,
                    "status": run.status if run else NEVER,
                    "safe_summary_or_error": (
                        _safe_summary_or_error(run) if run else None
                    ),
                    "supports_force": supports_force_run(
                        definition.task_name
                    ),
                }
            )

        purge_run = (
            normalize_run(
                latest_purge_raw,
                now=now,
                stale_seconds=self._stale_seconds,
            )
            if latest_purge_raw is not None
            else None
        )

        # Fetch slightly more than requested when a status filter is present so
        # stale STARTED rows that normalize to FAILURE are not missed.
        fetch_limit = (
            min(500, max(stream_limit * 3, stream_limit))
            if stream_status
            else stream_limit
        )
        recent_raw = self._repository.list_recent(
            limit=fetch_limit,
            task_name=stream_task_name,
        )
        recent = [
            normalize_run(run, now=now, stale_seconds=self._stale_seconds)
            for run in recent_raw
        ]
        if stream_status:
            recent = [run for run in recent if run.status == stream_status]
        recent = recent[:stream_limit]

        stream = [
            {
                "task_id": run.task_id,
                "task_name": run.task_name,
                "queue": run.queue,
                "status": run.status,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
                "duration_ms": run.duration_ms,
                "safe_summary": (
                    format_summary(run.task_name, run.summary_json)
                    if run.status == STATUS_SUCCESS
                    else None
                ),
                "error_type": run.error_type,
                "error_message": run.error_message,
                "triggered_by": run.triggered_by,
            }
            for run in recent
        ]

        return {
            "kpis": {
                "static_schedules": len(self._catalog),
                "running_now": int(running_now),
                "failed_24h": int(failed_24h),
                "last_nightly_purge": {
                    "task_name": NIGHTLY_PURGE_TASK,
                    "status": purge_run.status if purge_run else NEVER,
                    "started_at": purge_run.started_at if purge_run else None,
                    "duration_ms": purge_run.duration_ms if purge_run else None,
                },
            },
            "schedules": schedules,
            "stream": stream,
        }
