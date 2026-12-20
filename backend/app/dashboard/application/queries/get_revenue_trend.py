"""Revenue trend aggregation (7D / 30D) with local-day zero filling."""

from __future__ import annotations

from app.dashboard.application.dto import (
    RevenueTrendDTO,
    RevenueTrendPointDTO,
)
from app.dashboard.domain.repositories.dashboard_repository import (
    DashboardRepository,
)
from app.dashboard.domain.value_objects.dashboard_metrics import (
    local_day_window,
)

_RANGE_DAYS = {"7D": 7, "30D": 30}


class GetRevenueTrendHandler:
    def __init__(
        self, *, repository: DashboardRepository, timezone: str
    ) -> None:
        self._repository = repository
        self._timezone = timezone

    def handle(self, range_value: str) -> RevenueTrendDTO:
        normalized = (range_value or "7D").strip().upper()
        days = _RANGE_DAYS.get(normalized, 7)
        if normalized not in _RANGE_DAYS:
            normalized = "7D"

        window = local_day_window(self._timezone, days=days)
        rows = self._repository.revenue_trend(
            start=window.start_utc,
            end=window.end_utc,
            tz_offset=window.offset_str,
        )
        by_day = {row.day: row for row in rows}

        points = []
        for day in window.local_dates:
            row = by_day.get(day)
            points.append(
                RevenueTrendPointDTO(
                    date=day.isoformat(),
                    amount=round((row.amount_minor if row else 0) / 100, 2),
                    transactions=row.transactions if row else 0,
                )
            )
        return RevenueTrendDTO(range=normalized, points=points)
