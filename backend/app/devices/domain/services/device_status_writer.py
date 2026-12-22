"""Single writer for device reachability state.

Both paths that can change `devices.status` use this writer:

  * the scheduled `DeviceHealthService` check, and
  * ad-hoc admin/session reads wrapped by `ReachabilityAwareFactory`.

The writer updates the shared `ReachabilityRepository` and emits one change
notification (used to invalidate the dashboard's short-lived live snapshot).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable

from app.devices.domain.repositories.reachability_repository import (
    ReachabilityRepository,
)
from app.shared.clock import utcnow

logger = logging.getLogger(__name__)

StatusChangeHandler = Callable[[int], None]


class DeviceStatusWriter:
    def __init__(
        self,
        *,
        reachability: ReachabilityRepository,
        on_change: StatusChangeHandler | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._reachability = reachability
        self._on_change = on_change
        self._clock = clock

    def mark_reachable(
        self,
        device_id: int,
        at: datetime | None = None,
        latency_ms: int | None = None,
    ) -> None:
        self._reachability.mark_reachable(
            device_id, at or self._clock(), latency_ms=latency_ms
        )
        self._notify(device_id)

    def mark_unreachable(self, device_id: int, at: datetime | None = None) -> None:
        self._reachability.mark_unreachable(device_id, at or self._clock())
        self._notify(device_id)

    def _notify(self, device_id: int) -> None:
        if self._on_change is None:
            return
        try:
            self._on_change(device_id)
        except Exception:  # noqa: BLE001 - telemetry must never break a call
            logger.warning(
                "Device status change notification failed for %s",
                device_id,
                exc_info=True,
            )
