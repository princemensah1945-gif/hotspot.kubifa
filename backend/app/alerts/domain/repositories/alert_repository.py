"""Persistence port for alerts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, Sequence

from app.alerts.domain.entities.alert import Alert


@dataclass(frozen=True, slots=True)
class AlertCounts:
    """Counts used by the dashboard cards."""

    critical: int
    warning: int
    info: int
    resolved_today: int


class AlertRepository(Protocol):
    def add(self, alert: Alert) -> Alert:
        """Persist a new alert and return it with its id."""
        ...

    def update(self, alert: Alert) -> Alert:
        """Persist state/message changes."""
        ...

    def get(self, alert_id: int) -> Alert | None: ...

    def list(
        self,
        *,
        severity: str | None,
        source: str | None,
        status: str | None,
        created_from: datetime | None,
        created_to: datetime | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Alert], int]:
        """Return ``(items, total)`` for the requested page."""
        ...

    def find_open(
        self,
        *,
        source: str,
        device_id: int | None,
        dedup_key: str | None,
    ) -> Alert | None:
        """The open alert for this source/device/key, if one exists."""
        ...

    def list_open(
        self,
        *,
        source: str,
        device_id: int | None = None,
        dedup_key: str | None = None,
    ) -> Sequence[Alert]:
        """Every open alert matching the scope (used by auto-resolution)."""
        ...

    def counts(self, *, resolved_since: datetime) -> AlertCounts:
        """Unresolved counts by severity plus today's resolved count."""
        ...

    def purge_closed_before(self, cutoff: datetime) -> int:
        """Delete CLOSED incidents created before `cutoff`.

        Open incidents (ACTIVE/ACKNOWLEDGED/SNOOZED) are never touched: they
        are the current operational state, not log history. Returns the number
        of rows removed.
        """
        ...
