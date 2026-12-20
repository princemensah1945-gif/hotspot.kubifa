"""Last 10 successful transactions for the dashboard table."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.dashboard.application.dto import RecentTransactionDTO
from app.dashboard.domain.repositories.dashboard_repository import (
    DashboardRepository,
)


class GetRecentTransactionsHandler:
    def __init__(
        self, *, repository: DashboardRepository, timezone: str
    ) -> None:
        self._repository = repository
        self._timezone = timezone

    def handle(self, limit: int = 10) -> list[RecentTransactionDTO]:
        tz = ZoneInfo(self._timezone)
        size = max(1, min(limit, 50))
        # Global ledger: ExpressPay payments and manual voucher redemptions.
        rows = [
            *self._repository.recent_transactions(limit=size),
            *self._repository.recent_voucher_sales(limit=size),
        ]
        rows.sort(key=lambda row: row.occurred_at, reverse=True)
        result: list[RecentTransactionDTO] = []
        for row in rows[:size]:
            occurred = row.occurred_at
            if occurred.tzinfo is None:
                occurred = occurred.replace(tzinfo=UTC)
            local = occurred.astimezone(tz)
            result.append(
                RecentTransactionDTO(
                    id=row.id,
                    time=local.strftime("%H:%M"),
                    occurred_at=local.isoformat(),
                    user=row.mac_address or row.phone or "—",
                    plan_name=row.plan_name,
                    branch_name=row.branch_name,
                    source=row.source,
                    amount=round(row.amount_minor / 100, 2),
                )
            )
        return result
