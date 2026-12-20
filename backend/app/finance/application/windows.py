"""Local-time windows for the Finance period filter.

`today` / `week` / `month` are computed in the application timezone (Accra) and
converted back to the naive UTC the database stores, so a sale at 23:40 local
never lands on the next day. `custom` takes two dates and covers both fully.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.shared.clock import utcnow

PERIODS = ("today", "week", "month", "custom")


@dataclass(frozen=True, slots=True)
class FinanceWindow:
    start: datetime  # naive UTC
    end: datetime  # naive UTC


def _utc_naive(value: datetime, tz: ZoneInfo) -> datetime:
    return value.astimezone(tz).astimezone(UTC).replace(tzinfo=None)


def _midnight(day: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, tzinfo=tz)


def finance_windows(
    timezone: str,
    *,
    period: str = "today",
    start_date: date | None = None,
    end_date: date | None = None,
    now: datetime | None = None,
) -> tuple[FinanceWindow, FinanceWindow, FinanceWindow]:
    """Return ``(selected period, this week, this month)`` windows."""
    tz = ZoneInfo(timezone)
    current = now or utcnow()
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    local_now = current.astimezone(tz)
    today = local_now.date()

    week_start_date = today - timedelta(days=today.weekday())  # Monday
    month_start_date = today.replace(day=1)

    if period == "custom" and start_date is not None:
        first = start_date
        last = end_date or start_date
        if last < first:
            first, last = last, first
        period_window = FinanceWindow(
            start=_utc_naive(_midnight(first, tz), tz),
            end=_utc_naive(_midnight(last + timedelta(days=1), tz), tz),
        )
    elif period == "week":
        period_window = FinanceWindow(
            start=_utc_naive(_midnight(week_start_date, tz), tz),
            end=_utc_naive(current, tz),
        )
    elif period == "month":
        period_window = FinanceWindow(
            start=_utc_naive(_midnight(month_start_date, tz), tz),
            end=_utc_naive(current, tz),
        )
    else:  # today
        period_window = FinanceWindow(
            start=_utc_naive(_midnight(today, tz), tz),
            end=_utc_naive(current, tz),
        )

    week_window = FinanceWindow(
        start=_utc_naive(_midnight(week_start_date, tz), tz),
        end=_utc_naive(current, tz),
    )
    month_window = FinanceWindow(
        start=_utc_naive(_midnight(month_start_date, tz), tz),
        end=_utc_naive(current, tz),
    )
    return period_window, week_window, month_window
