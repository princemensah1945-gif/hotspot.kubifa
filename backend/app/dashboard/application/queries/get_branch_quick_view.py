"""Top 10 branches by today's revenue.

Status sourcing mirrors the pages that own each value:

* **Device status** comes from the centralized `devices` row.
* **RADIUS status** comes from the RADIUS Registry (`radius_configs.status`) -
  the same value the RADIUS page shows - so the dashboard can never disagree
  with the registry.

The only live value is "Users Now", which the router composition supplies from
the Sessions context.
"""

from __future__ import annotations

from typing import Callable

from app.dashboard.application.dto import BranchQuickViewDTO
from app.dashboard.domain.repositories.dashboard_repository import (
    DashboardRepository,
)
from app.dashboard.domain.value_objects.dashboard_metrics import (
    SessionMetrics,
    local_day_window,
)


class GetBranchQuickViewHandler:
    def __init__(
        self,
        *,
        repository: DashboardRepository,
        live_sessions: Callable[[], SessionMetrics],
        timezone: str,
    ) -> None:
        self._repository = repository
        self._live_sessions = live_sessions
        self._timezone = timezone

    def handle(self, limit: int = 10) -> list[BranchQuickViewDTO]:
        window = local_day_window(self._timezone, days=1)
        rows = self._repository.branch_quick_view(
            start=window.start_utc, end=window.end_utc, limit=limit
        )
        try:
            live = self._live_sessions()
        except Exception:  # noqa: BLE001 - branch table still renders
            live = SessionMetrics.empty()

        return [
            BranchQuickViewDTO(
                branch_id=row.branch_id,
                branch_name=row.branch_name,
                device_ip=row.device_ip,
                users_now=live.users_by_branch.get(row.branch_id, 0),
                device_status=row.device_status,
                radius_status=row.radius_status,
                revenue_today=round(row.revenue_minor / 100, 2),
                alerts_count=row.alerts_count,
            )
            for row in rows
        ]
