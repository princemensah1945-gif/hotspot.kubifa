"""Reachability writer port.

Every live router call is a reachability test. This port records the outcome so
`devices.status` / `devices.last_check` always reflect the last *real* check
instead of an old probe.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol


class ReachabilityRepository(Protocol):
    def mark_reachable(
        self,
        device_id: int,
        at: datetime,
        latency_ms: int | None = None,
    ) -> None:
        """Router answered: status ACTIVE, last_check = now."""
        ...

    def mark_unreachable(self, device_id: int, at: datetime) -> None:
        """Router did not answer: status UNREACHABLE, last_check = now."""
        ...
