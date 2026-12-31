"""Celery task for trimming durable task-run history."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from app.celery.celery import celery
from app.core.config import get_settings
from app.schedules.infrastructure.persistence.sqlalchemy.task_run_repo import (
    SqlAlchemyTaskRunLogRepository,
)
from app.shared.clock import utcnow
from app.shared.persistence.base import session_scope

logger = logging.getLogger(__name__)


@celery.task(name="schedules.purge_task_run_logs", bind=True, max_retries=0)
def purge_task_run_logs(
    self,  # noqa: ANN001
    days: int | None = None,
) -> dict[str, Any]:
    """Mark stale STARTED rows failed and delete task logs past retention."""

    settings = get_settings()
    if days is None:
        retention_days = settings.task_run_log_retention_days
        if retention_days <= 0:
            logger.info("Task-run log retention disabled (days=%s)", retention_days)
            return {
                "days": retention_days,
                "deleted": 0,
                "stale_marked": 0,
                "skipped": True,
            }
    else:
        retention_days = max(0, int(days))

    now = utcnow()
    stale_cutoff = now - timedelta(seconds=int(settings.task_run_stale_seconds))
    cutoff = now - timedelta(days=int(retention_days))
    with session_scope() as session:
        repository = SqlAlchemyTaskRunLogRepository(session)
        stale_marked = repository.mark_stale_started(stale_cutoff)
        if retention_days == 0:
            current_task_id = str(
                getattr(self.request, "id", "") or ""
            ) or None
            try:
                deleted = repository.purge_before(
                    cutoff, exclude_task_id=current_task_id
                )
            except TypeError:
                deleted = repository.purge_before(cutoff)
        else:
            deleted = repository.purge_before(cutoff)

    logger.info(
        "Task-run logs: deleted %s row(s) older than %s; marked %s stale",
        deleted,
        cutoff.isoformat(timespec="seconds"),
        stale_marked,
    )
    return {
        "days": int(retention_days),
        "deleted": deleted,
        "stale_marked": stale_marked,
        "skipped": False,
    }
