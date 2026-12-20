"""Redis cache helpers for the Admin Dashboard.

Only the expensive revenue/new-user aggregates keep the 60-second TTL. Health-
derived values are never cached here, so a device status change is visible on
the next summary request. The live-session snapshot has its own 10-second TTL
and is invalidated by `DeviceStatusWriter` when a device changes state.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime

from app.core.config import get_settings
from app.dashboard.domain.value_objects.dashboard_metrics import (
    SessionMetrics,
    local_day_window,
)
from app.shared.redis import get_redis

logger = logging.getLogger(__name__)

SUMMARY_COUNTERS_KEY = "dashboard:summary-counters:{date}"
SUMMARY_COUNTERS_TTL_SECONDS = 60
LIVE_SESSIONS_KEY = "dashboard:live-sessions"
LIVE_SESSIONS_TTL_SECONDS = 10


def summary_counters_key(now: datetime | None = None) -> str:
    window = local_day_window(get_settings().app_timezone, days=1, now=now)
    return SUMMARY_COUNTERS_KEY.format(date=window.local_dates[-1].isoformat())


def read_summary_counters() -> tuple[int, int] | None:
    """Return ``(revenue_minor, new_users)`` or None on a cache miss/error."""
    try:
        raw = get_redis().get(summary_counters_key())
        if not raw:
            return None
        data = json.loads(raw)
        return int(data["revenue_minor"]), int(data["new_users"])
    except Exception:  # noqa: BLE001 - cache must never break the dashboard
        logger.warning("Dashboard counter cache read failed", exc_info=True)
        return None


def write_summary_counters(revenue_minor: int, new_users: int) -> None:
    try:
        payload = json.dumps(
            {"revenue_minor": revenue_minor, "new_users": new_users}
        )
        get_redis().setex(
            summary_counters_key(), SUMMARY_COUNTERS_TTL_SECONDS, payload
        )
    except Exception:  # noqa: BLE001
        logger.warning("Dashboard counter cache write failed", exc_info=True)


def read_live_sessions() -> SessionMetrics | None:
    try:
        raw = get_redis().get(LIVE_SESSIONS_KEY)
        if not raw:
            return None
        data = json.loads(raw)
        return SessionMetrics(
            active_browsing=int(data["active_browsing"]),
            idle_paid=int(data["idle_paid"]),
            no_login=int(data["no_login"]),
            # Older cache payloads predate the bypassed counter.
            bypassed=int(data.get("bypassed") or 0),
            total_connected=int(data["total_connected"]),
            users_by_branch={
                int(branch_id): int(value)
                for branch_id, value in (data.get("users_by_branch") or {}).items()
            },
        )
    except Exception:  # noqa: BLE001
        logger.warning("Live-session cache read failed", exc_info=True)
        return None


def write_live_sessions(metrics: SessionMetrics) -> None:
    try:
        payload = json.dumps(
            {
                "active_browsing": metrics.active_browsing,
                "idle_paid": metrics.idle_paid,
                "no_login": metrics.no_login,
                "bypassed": metrics.bypassed,
                "total_connected": metrics.total_connected,
                "users_by_branch": {
                    str(branch_id): value
                    for branch_id, value in metrics.users_by_branch.items()
                },
            }
        )
        get_redis().setex(LIVE_SESSIONS_KEY, LIVE_SESSIONS_TTL_SECONDS, payload)
    except Exception:  # noqa: BLE001
        logger.warning("Live-session cache write failed", exc_info=True)


def invalidate_dashboard_health_cache() -> None:
    """Drop the live snapshot when a device changes reachability."""
    try:
        get_redis().delete(LIVE_SESSIONS_KEY)
    except Exception:  # noqa: BLE001 - invalidation is best effort
        logger.warning("Dashboard health cache invalidation failed", exc_info=True)
