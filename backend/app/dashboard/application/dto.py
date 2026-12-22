"""Transport-neutral DTOs for the Admin Dashboard API."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DashboardSummaryDTO:
    revenue_today: float
    active_sessions: int
    new_users_today: int
    devices_online: str
    warning_alerts: int
    critical_alerts: int
    capacity: str
    free_trial_claims: int
    free_trial_daily_cap: int
    banner_alert: str
    generated_at: str


@dataclass(frozen=True, slots=True)
class RevenueTrendPointDTO:
    date: str
    amount: float
    transactions: int


@dataclass(frozen=True, slots=True)
class RevenueTrendDTO:
    range: str
    points: list[RevenueTrendPointDTO]


@dataclass(frozen=True, slots=True)
class LiveSessionsBreakdownDTO:
    active_browsing: int
    idle_paid: int
    no_login: int
    bypassed: int
    total_connected: int


@dataclass(frozen=True, slots=True)
class RecentTransactionDTO:
    id: int
    time: str
    occurred_at: str
    user: str
    plan_name: str | None
    branch_name: str | None
    source: str
    amount: float


@dataclass(frozen=True, slots=True)
class BranchQuickViewDTO:
    branch_id: int
    branch_name: str
    device_ip: str | None
    users_now: int
    device_status: str
    radius_status: str
    revenue_today: float
    alerts_count: int
