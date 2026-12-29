"""Celery signal handlers that persist sanitized task execution history.

Registering these handlers is intentionally defensive: a logging failure must
never fail the underlying business task, and free-form arguments/kwargs are
never stored. Only task identity, timing, aggregate summary counters and
sanitized exception metadata reach `task_run_logs`.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from celery import signals

from app.schedules.application.schedule_catalog import resolve_queue
from app.schedules.application.task_run_sanitizer import (
    sanitize_error_message,
    sanitize_error_type,
    sanitize_summary,
)

logger = logging.getLogger(__name__)

_TRIGGER_VALUES = {"beat", "manual", "admin", "api"}
_REGISTERED = False


def _task_name(task: Any, sender: Any) -> str:
    raw = getattr(task, "name", None) or getattr(sender, "name", None)
    return str(raw or "unknown.task")[:128]


def _request_of(task: Any, sender: Any) -> Any:
    return getattr(task, "request", None) or getattr(sender, "request", None)


def _header(request: Any, name: str) -> Any:
    headers = getattr(request, "headers", None)
    if isinstance(headers, Mapping):
        return headers.get(name)
    return None


def _triggered_by(request: Any) -> tuple[str, int | None]:
    raw = str(_header(request, "triggered_by") or "").strip().lower()
    triggered_by = raw if raw in _TRIGGER_VALUES else "beat"
    raw_admin_id = _header(request, "triggered_by_admin_id")
    admin_id: int | None = None
    if raw_admin_id not in (None, ""):
        try:
            parsed = int(raw_admin_id)
            if parsed > 0:
                admin_id = parsed
        except (TypeError, ValueError):
            admin_id = None
    return triggered_by, admin_id


def _queue_for(task_name: str, task: Any, sender: Any, request: Any) -> str:
    delivery = getattr(request, "delivery_info", None)
    if isinstance(delivery, Mapping):
        routing_key = delivery.get("routing_key")
        if routing_key:
            return str(routing_key)[:64]
    app = getattr(task, "app", None) or getattr(sender, "app", None)
    conf = getattr(app, "conf", None)
    routes = getattr(conf, "task_routes", None)
    default_queue = getattr(conf, "task_default_queue", None)
    return resolve_queue(
        task_name,
        task_routes=routes if isinstance(routes, dict) else {},
        default_queue=default_queue,
    )[:64]


def record_task_started(
    *,
    task_id: str,
    task_name: str,
    queue: str | None,
    started_at: Any,
    triggered_by: str = "beat",
    triggered_by_admin_id: int | None = None,
) -> bool:
    """Persist a STARTED row; public for signal and unit-test use."""

    from app.schedules.infrastructure.persistence.sqlalchemy.task_run_repo import (
        SqlAlchemyTaskRunLogRepository,
    )
    from app.shared.clock import utcnow
    from app.shared.persistence.base import session_scope

    try:
        with session_scope() as session:
            SqlAlchemyTaskRunLogRepository(session).start_run(
                task_id=task_id[:128],
                task_name=task_name[:128],
                queue=queue[:64] if queue else None,
                started_at=started_at or utcnow(),
                triggered_by=triggered_by,
                triggered_by_admin_id=triggered_by_admin_id,
            )
        return True
    except Exception as exc:  # noqa: BLE001 - logging must never break tasks
        logger.warning(
            "Could not record STARTED task run for %s: %s",
            task_name,
            exc.__class__.__name__,
        )
        return False


def record_task_success(
    *,
    task_id: str,
    task_name: str,
    retval: Any,
    finished_at: Any = None,
) -> bool:
    from app.schedules.infrastructure.persistence.sqlalchemy.task_run_repo import (
        SqlAlchemyTaskRunLogRepository,
    )
    from app.shared.clock import utcnow
    from app.shared.persistence.base import session_scope

    try:
        summary = sanitize_summary(task_name, retval)
        with session_scope() as session:
            SqlAlchemyTaskRunLogRepository(session).finish_success(
                task_id=task_id[:128],
                finished_at=finished_at or utcnow(),
                summary_json=summary,
            )
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Could not record SUCCESS task run for %s: %s",
            task_name,
            exc.__class__.__name__,
        )
        return False


def record_task_failure(
    *,
    task_id: str,
    task_name: str,
    exception: BaseException | None,
    finished_at: Any = None,
) -> bool:
    from app.schedules.infrastructure.persistence.sqlalchemy.task_run_repo import (
        SqlAlchemyTaskRunLogRepository,
    )
    from app.shared.clock import utcnow
    from app.shared.persistence.base import session_scope

    try:
        error_type = sanitize_error_type(exception)
        error_message = sanitize_error_message(exception)
        with session_scope() as session:
            SqlAlchemyTaskRunLogRepository(session).finish_failure(
                task_id=task_id[:128],
                finished_at=finished_at or utcnow(),
                error_type=error_type,
                error_message=error_message,
            )
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Could not record FAILURE task run for %s: %s",
            task_name,
            exc.__class__.__name__,
        )
        return False


def _on_task_prerun(
    sender: Any = None,
    task_id: str | None = None,
    task: Any = None,
    **_: Any,
) -> None:
    request = _request_of(task, sender)
    resolved_id = str(task_id or getattr(request, "id", "") or "")[:128]
    if not resolved_id:
        return
    task_name = _task_name(task, sender)
    triggered_by, admin_id = _triggered_by(request)
    record_task_started(
        task_id=resolved_id,
        task_name=task_name,
        queue=_queue_for(task_name, task, sender, request),
        started_at=None,
        triggered_by=triggered_by,
        triggered_by_admin_id=admin_id,
    )


def _on_task_postrun(
    sender: Any = None,
    task_id: str | None = None,
    task: Any = None,
    state: str | None = None,
    retval: Any = None,
    **_: Any,
) -> None:
    if state != "SUCCESS":
        return
    request = _request_of(task, sender)
    resolved_id = str(task_id or getattr(request, "id", "") or "")[:128]
    if not resolved_id:
        return
    task_name = _task_name(task, sender)
    record_task_success(
        task_id=resolved_id,
        task_name=task_name,
        retval=retval,
    )


def _on_task_failure(
    sender: Any = None,
    task_id: str | None = None,
    task: Any = None,
    exception: BaseException | None = None,
    **_: Any,
) -> None:
    request = _request_of(task, sender)
    resolved_id = str(task_id or getattr(request, "id", "") or "")[:128]
    if not resolved_id:
        return
    task_name = _task_name(task, sender)
    record_task_failure(
        task_id=resolved_id,
        task_name=task_name,
        exception=exception,
    )


def register_task_run_signals() -> None:
    """Connect task logging once per process."""

    global _REGISTERED
    if _REGISTERED:
        return
    signals.task_prerun.connect(
        _on_task_prerun,
        weak=False,
        dispatch_uid="hotspot-task-run-prerun",
    )
    signals.task_postrun.connect(
        _on_task_postrun,
        weak=False,
        dispatch_uid="hotspot-task-run-postrun",
    )
    signals.task_failure.connect(
        _on_task_failure,
        weak=False,
        dispatch_uid="hotspot-task-run-failure",
    )
    _REGISTERED = True
