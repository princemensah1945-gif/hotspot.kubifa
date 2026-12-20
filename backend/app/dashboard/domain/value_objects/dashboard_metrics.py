"""Dashboard value objects and the shared local-time window helper.

Every "today" / daily bucket is computed in `APP_TIMEZONE` (Africa/Accra),
then converted to naive UTC for the MySQL query. MySQL stores naive UTC, so
the app timezone never leaks into stored timestamps.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Mapping
from zoneinfo import ZoneInfo

from app.shared.clock import utcnow


@dataclass(frozen=True, slots=True)
class RevenueMetrics:
    today_minor: int


@dataclass(frozen=True, slots=True)
class SessionMetrics:
    active_browsing: int
    idle_paid: int
    no_login: int
    bypassed: int
    total_connected: int
    users_by_branch: Mapping[int, int]

    @classmethod
    def empty(cls) -> "SessionMetrics":
        return cls(
            active_browsing=0,
            idle_paid=0,
            no_login=0,
            bypassed=0,
            total_connected=0,
            users_by_branch={},
        )


@dataclass(frozen=True, slots=True)
class DeviceMetrics:
    online: int
    total: int
    max_capacity: int


@dataclass(frozen=True, slots=True)
class AlertMetrics:
    critical_active: int
    warning_active: int


@dataclass(frozen=True, slots=True)
class CapacityMetrics:
    connected: int
    maximum: int


@dataclass(frozen=True, slots=True)
class TimeWindow:
    start_utc: datetime
    end_utc: datetime
    local_dates: tuple[date, ...]
    offset_str: str


def local_day_window(
    timezone: str,
    *,
    days: int = 1,
    now: datetime | None = None,
) -> TimeWindow:
    """Return the local day/range window plus its MySQL UTC offset string."""
    tz = ZoneInfo(timezone)
    current = now or utcnow()
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)

    local_now = current.astimezone(tz)
    span = max(1, int(days))
    end_date = local_now.date() + timedelta(days=1)
    start_date = local_now.date() - timedelta(days=span - 1)

    start_local = datetime.combine(start_date, time.min, tzinfo=tz)
    end_local = datetime.combine(end_date, time.min, tzinfo=tz)

    offset = start_local.utcoffset() or timedelta(0)
    total_seconds = int(offset.total_seconds())
    sign = "+" if total_seconds >= 0 else "-"
    absolute = abs(total_seconds)
    offset_str = f"{sign}{absolute // 3600:02d}:{(absolute % 3600) // 60:02d}"

    return TimeWindow(
        start_utc=start_local.astimezone(UTC).replace(tzinfo=None),
        end_utc=end_local.astimezone(UTC).replace(tzinfo=None),
        local_dates=tuple(
            start_date + timedelta(days=index) for index in range(span)
        ),
        offset_str=offset_str,
    )
