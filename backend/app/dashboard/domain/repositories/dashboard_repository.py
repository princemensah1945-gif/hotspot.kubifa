"""Repository port for the dashboard's cross-table SQL aggregations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class RevenueTrendRow:
    day: date
    amount_minor: int
    transactions: int


@dataclass(frozen=True, slots=True)
class RecentTransactionRow:
    id: int
    occurred_at: datetime
    mac_address: str | None
    phone: str | None
    plan_name: str | None
    branch_name: str | None
    source: str
    amount_minor: int


@dataclass(frozen=True, slots=True)
class BranchQuickViewRow:
    branch_id: int
    branch_name: str
    device_ip: str | None
    device_status: str
    radius_status: str
    revenue_minor: int
    alerts_count: int


class DashboardRepository(Protocol):
    def revenue_today(self, *, start: datetime, end: datetime) -> int: ...

    def new_users_today(self, *, start: datetime, end: datetime) -> int: ...

    def device_counts(self) -> tuple[int, int]:
        """Return ``(active, total)`` devices from the centralized status."""
        ...

    def max_capacity(self) -> int: ...

    def free_trial_stats(self, *, since: datetime) -> tuple[int, int]:
        """Return ``(daily_cap, claims)`` globally for active free trials."""
        ...

    def active_alert_counts(self) -> tuple[int, int]:
        """Return ``(critical_active, warning_active)``."""
        ...

    def revenue_trend(
        self, *, start: datetime, end: datetime, tz_offset: str
    ) -> list[RevenueTrendRow]: ...

    def recent_transactions(self, *, limit: int) -> list[RecentTransactionRow]: ...

    def recent_voucher_sales(self, *, limit: int) -> list[RecentTransactionRow]:
        """Successful MANUAL redemptions, newest first (Global Ledger source)."""
        ...

    def branch_quick_view(
        self, *, start: datetime, end: datetime, limit: int
    ) -> list[BranchQuickViewRow]: ...
