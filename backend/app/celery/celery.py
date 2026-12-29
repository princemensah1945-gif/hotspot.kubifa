"""Celery application wired to Redis.

Lives at app/celery/celery.py. The Celery instance is called `celery`, so every
entry point can use the short form:

    celery -A app.celery.celery:celery worker
    celery -A app.celery.celery:celery beat
    celery -A app.celery.celery:celery inspect ping

Only one task exists - `dioresaconnect.ping` - so acceptance criterion (d)
("dispatch a task and retrieve its result") can be verified without any
business logic.

Adding a queue: add it to the routing below, then start a worker with
`--queues=<name>` (see docker-compose.yml -> celery-worker).
"""

from __future__ import annotations

from datetime import timedelta

from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings
from app.schedules.infrastructure.celery_signals import register_task_run_signals

settings = get_settings()

celery = Celery(
    "dioresaconnect",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    result_expires=3600,
    broker_connection_retry_on_startup=True,
    task_default_queue="default",
    # Logical queues the platform will need. Workers subscribe to all of them.
    task_routes={
        "reports.*": {"queue": "reports"},
        "vouchers.*": {"queue": "vouchers"},
        "finance.*": {"queue": "default"},
        "alerts.*": {"queue": "alerts"},
        "vpn.*": {"queue": "alerts"},
        "health.*": {"queue": "default"},
    },
    # Task modules registered on worker start.
    imports=(
        "app.alerts.infrastructure.background_tasks.alert_retention_task",
        "app.alerts.infrastructure.background_tasks.device_ping_task",
        "app.alerts.infrastructure.background_tasks.html_match_task",
        "app.finance.infrastructure.tasks",
        "app.radius.infrastructure.tasks",
        "app.schedules.infrastructure.tasks",
        "app.vouchers.infrastructure.tasks",
        "app.vpn.infrastructure.tasks",
    ),
    # Orphaned PENDING payments are reconciled every five minutes; RADIUS
    # Status-Server health is re-probed on the configured interval; alerts
    # ping every router every minute and compare HTML every 15 minutes.
    beat_schedule={
        "reconcile-pending-payments": {
            "task": "finance.reconcile_pending_transactions",
            "schedule": 300.0,
        },
        "retry-unfulfilled-payments": {
            "task": "finance.retry_fulfillments",
            "schedule": 60.0,
        },
        "check-radius-health": {
            "task": "radius.check_health",
            "schedule": float(settings.radius_status_interval_seconds),
        },
        "ping-devices": {
            "task": "alerts.device_ping",
            "schedule": float(settings.alert_ping_interval_seconds),
        },
        "check-html-match": {
            "task": "alerts.html_match",
            "schedule": float(settings.alert_html_interval_seconds),
        },
        "check-vpn-health": {
            "task": "vpn.check_health",
            "schedule": float(settings.vpn_health_interval_seconds),
        },
        # Fair Usage Policy: watch radacct usage for unlimited plans and
        # throttle crossed sessions via CoA-Request.
        "enforce-fup": {
            "task": "vouchers.enforce_fup",
            "schedule": float(settings.fup_live_check_interval_seconds),
        },
        # Free-trial expiry: apply CHARGE / CUT_OFF / RUN_DOWN.
        "expire-trials": {
            "task": "vouchers.expire_trials",
            "schedule": 30.0,
        },
        # Hard expiry for paid vouchers: disconnect + mark EXPIRED.
        "expire-paid-vouchers": {
            "task": "vouchers.expire_paid",
            "schedule": 30.0,
        },
        # Live reconciliation: sync IN_USE/USED with the router and disconnect
        # any session whose remaining time is exhausted.
        "enforce-entitlements": {
            "task": "vouchers.enforce_entitlements",
            "schedule": float(settings.entitlement_sweep_interval_seconds),
        },
        # Hard data cap watcher: reads live router byte counters and tears
        # down capped sessions immediately when the allowance is reached.
        "enforce-data-caps": {
            "task": "vouchers.enforce_data_caps",
            "schedule": float(settings.data_cap_watch_interval_seconds),
        },
        # Trim durable task-run history (and mark stale STARTED rows failed)
        # once a day at 00:05 UTC.
        "purge-task-run-logs": {
            "task": "schedules.purge_task_run_logs",
            "schedule": crontab(hour=0, minute=5),
        },
    },
)

# Retention purges run on the retention window itself, not every midnight:
# ALERT_LOG_RETENTION_DAYS (default 30) and VOUCHER_EXPIRED_RETENTION_DAYS
# (default 30). 0 disables the schedule entirely.
_alert_retention_days = int(settings.alert_log_retention_days or 0)
_voucher_retention_days = int(settings.voucher_expired_retention_days or 0)
if _alert_retention_days > 0:
    celery.conf.beat_schedule["purge-incident-log"] = {
        "task": "alerts.purge_incident_log",
        "schedule": timedelta(days=_alert_retention_days),
    }
if _voucher_retention_days > 0:
    celery.conf.beat_schedule["purge-expired-vouchers"] = {
        "task": "vouchers.purge_expired",
        "schedule": timedelta(days=_voucher_retention_days),
    }
# Persist sanitized STARTED/SUCCESS/FAILURE task-run history for every task.
register_task_run_signals()


@celery.task(name="dioresaconnect.ping", bind=True)
def ping(self, message: str = "pong") -> dict[str, str]:  # noqa: ANN001
    """Self-test task: returns the message and the worker hostname."""
    return {"message": message, "worker": self.request.hostname or "unknown"}
