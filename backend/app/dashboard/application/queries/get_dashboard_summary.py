"""Dashboard summary with a narrow 60s cache.

Only the expensive revenue/new-user aggregates are cached. Device counts,
alert counts and the live-session snapshot are read on every request (the
live snapshot has its own 10s cache), so a centralized health status change is
not hidden behind the summary cache.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Callable

from app.dashboard.application.cache import (
    read_summary_counters,
    write_summary_counters,
)
from app.dashboard.application.dto import DashboardSummaryDTO
from app.dashboard.domain.repositories.dashboard_repository import (
    DashboardRepository,
)
from app.dashboard.domain.value_objects.dashboard_metrics import (
    SessionMetrics,
    TimeWindow,
    local_day_window,
)

logger = logging.getLogger(__name__)


class GetDashboardSummaryHandler:
    def __init__(
        self,
        *,
        repository: DashboardRepository,
        live_sessions: Callable[[], SessionMetrics],
        timezone: str,
        voucher_revenue: Callable[[datetime, datetime], int] | None = None,
    ) -> None:
        self._repository = repository
        self._live_sessions = live_sessions
        self._timezone = timezone
        self._voucher_revenue = voucher_revenue

    def handle(self) -> DashboardSummaryDTO:
        window = local_day_window(self._timezone, days=1)

        counters = read_summary_counters()
        if counters is None:
            revenue_minor = self._repository.revenue_today(
                start=window.start_utc, end=window.end_utc
            )
            new_users = self._repository.new_users_today(
                start=window.start_utc, end=window.end_utc
            )
            write_summary_counters(revenue_minor, new_users)
        else:
            revenue_minor, new_users = counters

        # Health-derived values are never cached: the next request after the
        # centralized health writer updates `devices.status` sees the change.
        active_devices, total_devices = self._repository.device_counts()
        critical_alerts, warning_alerts = self._repository.active_alert_counts()
        max_capacity = self._repository.max_capacity()
        live = self._load_live_sessions()
        # Voucher redemptions are money too; the Finance ledger is the source.
        voucher_minor = self._voucher_revenue_minor(window)

        return DashboardSummaryDTO(
            revenue_today=round((revenue_minor + voucher_minor) / 100, 2),
            # "Active Sessions" is the live hotspot population (users logged in
            # on the routers), not the count of ACTIVE devices: a reachable
            # router with an empty `/ip/hotspot/active` table must read 0.
            active_sessions=live.active_browsing + live.idle_paid,
            new_users_today=new_users,
            devices_online=f"{active_devices}/{total_devices}",
            critical_alerts=critical_alerts,
            capacity=f"{live.total_connected}/{max_capacity} Users",
            banner_alert=(
                f"{warning_alerts} warnings. "
                f"{active_devices}/{total_devices} devices online. "
                f"{live.total_connected} users connected."
            ),
            generated_at=datetime.now(UTC).isoformat(),
        )

    # --------------------------------------------------------------- helpers --
    def _load_live_sessions(self) -> SessionMetrics:
        try:
            return self._live_sessions()
        except Exception:  # noqa: BLE001 - live router data is best-effort
            logger.exception("Could not read live sessions for the dashboard")
            return SessionMetrics.empty()

    def _voucher_revenue_minor(self, window: TimeWindow) -> int:
        if self._voucher_revenue is None:
            return 0
        try:
            return self._voucher_revenue(window.start_utc, window.end_utc)
        except Exception:  # noqa: BLE001 - the card must still render
            logger.exception("Could not read voucher revenue for the dashboard")
            return 0

