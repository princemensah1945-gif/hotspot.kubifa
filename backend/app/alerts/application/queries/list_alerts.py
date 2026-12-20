"""List alerts with filters plus the dashboard card counts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.alerts.application.dto import (
    AlertDTO,
    AlertPageDTO,
    AlertSummaryDTO,
)
from app.alerts.domain.services.alert_service import AlertService
from app.shared.clock import utcnow

MAX_PAGE_SIZE = 200
_RANGE_DAYS = {"7d": 7, "30d": 30}


@dataclass(frozen=True, slots=True)
class ListAlertsQuery:
    severity: str | None = None
    source: str | None = None
    status: str | None = None
    range: str = "all"
    page: int = 1
    page_size: int = 50


class ListAlertsHandler:
    def __init__(self, service: AlertService) -> None:
        self._service = service

    def handle(self, query: ListAlertsQuery) -> AlertPageDTO:
        page = max(1, query.page)
        page_size = min(max(1, query.page_size), MAX_PAGE_SIZE)
        created_from = _range_start(query.range)

        listing = self._service.list(
            severity=query.severity,
            source=query.source,
            status=query.status,
            created_from=created_from,
            created_to=None,
            offset=(page - 1) * page_size,
            limit=page_size,
        )
        return AlertPageDTO(
            items=[AlertDTO.from_entity(alert) for alert in listing.items],
            total=listing.total,
            page=page,
            page_size=page_size,
            summary=AlertSummaryDTO(
                critical=listing.counts.critical,
                warning=listing.counts.warning,
                info=listing.counts.info,
                resolved_today=listing.counts.resolved_today,
            ),
        )


def _range_start(range_value: str) -> datetime | None:
    now = utcnow()
    value = (range_value or "all").strip().lower()
    if value == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    days = _RANGE_DAYS.get(value)
    if days is not None:
        return now - timedelta(days=days)
    return None
