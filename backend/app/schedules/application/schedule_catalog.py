"""Static Celery beat schedule catalog and safe cadence/queue labels."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from fnmatch import fnmatchcase
from typing import Any

FORCE_RUN_TASKS: frozenset[str] = frozenset(
    {
        "vouchers.purge_expired",
        "alerts.purge_incident_log",
        "schedules.purge_task_run_logs",
    }
)


def supports_force_run(task_name: str) -> bool:
    """Retention purges accept a force override (ignore cutoff days)."""
    return task_name in FORCE_RUN_TASKS


TASK_DESCRIPTIONS: dict[str, str] = {
    "finance.reconcile_pending_transactions": "Reconcile pending ExpressPay payments",
    "finance.retry_fulfillments": "Retry unfulfilled voucher provisioning",
    "radius.check_health": "Probe RADIUS servers",
    "alerts.device_ping": "Ping routers and update device health",
    "alerts.html_match": "Compare local templates with router HTML",
    "vpn.check_health": "Check WireGuard hub peer health",
    "alerts.purge_incident_log": "Trim closed incident log",
    "vouchers.purge_expired": "Nightly voucher retention purge",
    "vouchers.enforce_fup": "Enforce fair usage limits",
    "vouchers.expire_trials": "Advance expired free trials",
    "vouchers.expire_paid": "Expire paid vouchers",
    "vouchers.enforce_entitlements": "Reconcile sessions and entitlements",
    "vouchers.enforce_data_caps": "Enforce hard data caps immediately",
    "schedules.purge_task_run_logs": "Trim old task run logs",
}


@dataclass(frozen=True, slots=True)
class ScheduleDefinition:
    beat_entry: str
    task_name: str
    cadence: str
    queue: str
    description: str


def _single_cron_value(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        return int(stripped) if stripped.isdigit() else None
    if isinstance(value, (set, frozenset, list, tuple)) and len(value) == 1:
        return _single_cron_value(next(iter(value)))
    return None


def format_cadence(schedule: Any) -> str:
    """Render a Celery interval/crontab as a concise UTC cadence label."""

    if hasattr(schedule, "hour") and hasattr(schedule, "minute") and not isinstance(
        schedule, (int, float, timedelta)
    ):
        hour = _single_cron_value(getattr(schedule, "hour", None))
        minute = _single_cron_value(getattr(schedule, "minute", None))
        if hour is not None and minute is not None:
            return f"{hour:02d}:{minute:02d} UTC daily"
        return str(schedule)

    if isinstance(schedule, timedelta):
        seconds = schedule.total_seconds()
    else:
        try:
            seconds = float(schedule)
        except (TypeError, ValueError):
            return str(schedule) or "custom"

    if seconds >= 86_400 and seconds % 86_400 == 0:
        return f"every {int(seconds // 86_400)}d"
    if seconds == int(seconds):
        return f"every {int(seconds)}s"
    return f"every {seconds:g}s"


def resolve_queue(
    task_name: str,
    *,
    task_routes: dict[str, Any] | None,
    default_queue: str | None,
) -> str:
    """Resolve the effective queue using the same wildcard routes Celery uses."""

    fallback = str(default_queue or "default")
    for pattern, route in (task_routes or {}).items():
        if not isinstance(pattern, str) or not fnmatchcase(task_name, pattern):
            continue
        if isinstance(route, dict):
            queue = route.get("queue")
            return str(queue) if queue else fallback
        if isinstance(route, str) and route:
            return route
    return fallback


def build_schedule_catalog(
    beat_schedule: dict[str, Any] | None,
    *,
    task_routes: dict[str, Any] | None = None,
    default_queue: str | None = None,
) -> list[ScheduleDefinition]:
    """Build the static schedule list in beat definition order."""

    catalog: list[ScheduleDefinition] = []
    for beat_entry, config in (beat_schedule or {}).items():
        if not isinstance(config, dict):
            continue
        task_name = str(config.get("task") or "").strip()
        if not task_name:
            continue
        options = config.get("options")
        explicit_queue = (
            options.get("queue") if isinstance(options, dict) else None
        )
        queue = (
            str(explicit_queue)
            if explicit_queue
            else resolve_queue(
                task_name,
                task_routes=task_routes,
                default_queue=default_queue,
            )
        )
        catalog.append(
            ScheduleDefinition(
                beat_entry=str(beat_entry),
                task_name=task_name,
                cadence=format_cadence(config.get("schedule")),
                queue=queue,
                description=TASK_DESCRIPTIONS.get(
                    task_name, "Scheduled Celery task"
                ),
            )
        )
    return catalog
