"""Read model for one persisted Celery task execution."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

STATUS_STARTED = "STARTED"
STATUS_SUCCESS = "SUCCESS"
STATUS_FAILURE = "FAILURE"

TASK_RUN_STATUSES = (STATUS_STARTED, STATUS_SUCCESS, STATUS_FAILURE)


@dataclass(frozen=True, slots=True)
class TaskRun:
    """One `task_run_logs` row, with sanitized summary metadata."""

    id: int | None
    task_id: str
    task_name: str
    queue: str | None
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    duration_ms: int | None = None
    summary_json: dict[str, Any] | None = None
    error_type: str | None = None
    error_message: str | None = None
    triggered_by: str = "beat"
    triggered_by_admin_id: int | None = None
