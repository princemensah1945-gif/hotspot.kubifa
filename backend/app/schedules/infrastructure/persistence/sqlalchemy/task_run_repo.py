"""SQLAlchemy repository for `task_run_logs`."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.schedules.domain.entities.task_run import (
    STATUS_FAILURE,
    STATUS_STARTED,
    STATUS_SUCCESS,
    TaskRun,
)
from app.schedules.infrastructure.persistence.sqlalchemy.models import (
    TaskRunLogModel,
)


def _duration_ms(started_at: datetime, finished_at: datetime) -> int:
    return max(0, int(round((finished_at - started_at).total_seconds() * 1000)))


class SqlAlchemyTaskRunLogRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ----------------------------------------------------------- mutations --
    def start_run(
        self,
        *,
        task_id: str,
        task_name: str,
        queue: str | None,
        started_at: datetime,
        triggered_by: str = "beat",
        triggered_by_admin_id: int | None = None,
    ) -> TaskRun:
        """Insert STARTED, or reset an existing row for the same task_id."""

        existing = (
            self._session.execute(
                select(TaskRunLogModel).where(
                    TaskRunLogModel.task_id == task_id
                )
            )
            .scalars()
            .first()
        )
        if existing is None:
            row = TaskRunLogModel(
                task_name=task_name,
                task_id=task_id,
                queue=queue,
                status=STATUS_STARTED,
                started_at=started_at,
                finished_at=None,
                duration_ms=None,
                summary_json=None,
                error_type=None,
                error_message=None,
                triggered_by=triggered_by,
                triggered_by_admin_id=triggered_by_admin_id,
                created_at=started_at,
            )
            self._session.add(row)
        else:
            row = existing
            row.task_name = task_name
            row.queue = queue
            row.status = STATUS_STARTED
            row.started_at = started_at
            row.finished_at = None
            row.duration_ms = None
            row.summary_json = None
            row.error_type = None
            row.error_message = None
            row.triggered_by = triggered_by
            row.triggered_by_admin_id = triggered_by_admin_id
        self._session.flush()
        return _to_entity(row)

    def finish_success(
        self,
        *,
        task_id: str,
        finished_at: datetime,
        summary_json: dict[str, Any] | None,
    ) -> bool:
        row = (
            self._session.execute(
                select(TaskRunLogModel).where(
                    TaskRunLogModel.task_id == task_id
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            return False
        row.status = STATUS_SUCCESS
        row.finished_at = finished_at
        row.duration_ms = _duration_ms(row.started_at, finished_at)
        row.summary_json = summary_json or {}
        row.error_type = None
        row.error_message = None
        self._session.flush()
        return True

    def finish_failure(
        self,
        *,
        task_id: str,
        finished_at: datetime,
        error_type: str,
        error_message: str | None,
    ) -> bool:
        row = (
            self._session.execute(
                select(TaskRunLogModel).where(
                    TaskRunLogModel.task_id == task_id
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            return False
        row.status = STATUS_FAILURE
        row.finished_at = finished_at
        row.duration_ms = _duration_ms(row.started_at, finished_at)
        row.summary_json = None
        row.error_type = error_type[:128]
        row.error_message = error_message
        self._session.flush()
        return True

    def mark_stale_started(self, cutoff: datetime) -> int:
        """Mark STARTED rows older than cutoff as FAILURE/StaleTask."""

        result = self._session.execute(
            update(TaskRunLogModel)
            .where(
                TaskRunLogModel.status == STATUS_STARTED,
                TaskRunLogModel.started_at < cutoff,
            )
            .values(
                status=STATUS_FAILURE,
                error_type="StaleTask",
                error_message=(
                    "Task did not finish within the stale threshold."
                ),
            )
        )
        self._session.flush()
        return int(result.rowcount or 0)

    def purge_before(
        self,
        cutoff: datetime,
        *,
        exclude_task_id: str | None = None,
    ) -> int:
        filters = [TaskRunLogModel.started_at < cutoff]
        if exclude_task_id:
            filters.append(TaskRunLogModel.task_id != exclude_task_id)
        result = self._session.execute(
            delete(TaskRunLogModel).where(*filters)
        )
        self._session.flush()
        return int(result.rowcount or 0)

    # ------------------------------------------------------------- queries --
    def latest_by_task(self, task_names: list[str]) -> dict[str, TaskRun]:
        if not task_names:
            return {}
        latest_ids = (
            select(
                TaskRunLogModel.task_name.label("task_name"),
                func.max(TaskRunLogModel.id).label("max_id"),
            )
            .where(TaskRunLogModel.task_name.in_(task_names))
            .group_by(TaskRunLogModel.task_name)
            .subquery()
        )
        rows = (
            self._session.execute(
                select(TaskRunLogModel)
                .join(latest_ids, TaskRunLogModel.id == latest_ids.c.max_id)
            )
            .scalars()
            .all()
        )
        return {row.task_name: _to_entity(row) for row in rows}

    def latest_for_task(self, task_name: str) -> TaskRun | None:
        row = (
            self._session.execute(
                select(TaskRunLogModel)
                .where(TaskRunLogModel.task_name == task_name)
                .order_by(
                    TaskRunLogModel.started_at.desc(),
                    TaskRunLogModel.id.desc(),
                )
                .limit(1)
            )
            .scalars()
            .first()
        )
        return None if row is None else _to_entity(row)

    def count_running(self, *, stale_cutoff: datetime) -> int:
        return int(
            self._session.execute(
                select(func.count())
                .select_from(TaskRunLogModel)
                .where(
                    TaskRunLogModel.status == STATUS_STARTED,
                    TaskRunLogModel.started_at >= stale_cutoff,
                )
            ).scalar_one()
        )

    def count_failed_since(self, since: datetime) -> int:
        return int(
            self._session.execute(
                select(func.count())
                .select_from(TaskRunLogModel)
                .where(
                    TaskRunLogModel.status == STATUS_FAILURE,
                    TaskRunLogModel.started_at >= since,
                )
            ).scalar_one()
        )

    def list_recent(
        self,
        *,
        limit: int = 50,
        status: str | None = None,
        task_name: str | None = None,
    ) -> list[TaskRun]:
        filters = []
        if status:
            filters.append(TaskRunLogModel.status == status)
        if task_name:
            filters.append(TaskRunLogModel.task_name == task_name)
        rows = (
            self._session.execute(
                select(TaskRunLogModel)
                .where(*filters)
                .order_by(
                    TaskRunLogModel.started_at.desc(),
                    TaskRunLogModel.id.desc(),
                )
                .limit(max(1, int(limit)))
            )
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows]


def _to_entity(row: TaskRunLogModel) -> TaskRun:
    summary = row.summary_json
    if not isinstance(summary, dict):
        summary = None
    return TaskRun(
        id=row.id,
        task_id=row.task_id,
        task_name=row.task_name,
        queue=row.queue,
        status=row.status,
        started_at=row.started_at,
        finished_at=row.finished_at,
        duration_ms=row.duration_ms,
        summary_json=summary,
        error_type=row.error_type,
        error_message=row.error_message,
        triggered_by=row.triggered_by,
        triggered_by_admin_id=row.triggered_by_admin_id,
    )
