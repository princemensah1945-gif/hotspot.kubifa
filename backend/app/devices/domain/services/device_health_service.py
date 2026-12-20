"""Centralized periodic device reachability check.

This is the **only** place that decides whether a router is online for the
scheduled health check. It:

  1. opens the device's own API session and calls `identity()`;
  2. writes `devices.status` + `devices.last_check` through the shared
     `ReachabilityRepository` (recovery is visible immediately);
  3. maintains the consecutive-failure counter used by the alert threshold.

The Alerts context consumes the returned `DeviceHealthOutcome`; it must not
open its own ad-hoc connection for the offline check. Ad-hoc admin reads keep
using `ReachabilityAwareFactory`, which writes through the same repository.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Callable

from app.devices.domain.entities.device import ACTIVE, UNREACHABLE, Device
from app.devices.domain.exceptions import DeviceError
from app.devices.domain.repositories.device_failure_counter import (
    DeviceFailureCounter,
)
from app.devices.domain.services.device_status_writer import DeviceStatusWriter
from app.shared.clock import utcnow

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DeviceHealthOutcome:
    """One centralized health verdict for a device."""

    device_id: int
    host_ip: str
    online: bool
    status: str
    detail: str | None
    checked_at: datetime
    consecutive_failures: int
    alert_threshold: int

    @property
    def should_alert(self) -> bool:
        return not self.online and self.consecutive_failures >= self.alert_threshold


class DeviceHealthService:
    def __init__(
        self,
        *,
        adapters: "AdapterFactory",
        status_writer: DeviceStatusWriter,
        failures: DeviceFailureCounter,
        alert_threshold: int = 3,
        failure_ttl_seconds: int = 900,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._adapters = adapters
        self._status = status_writer
        self._failures = failures
        self._alert_threshold = max(1, int(alert_threshold))
        self._failure_ttl_seconds = max(1, int(failure_ttl_seconds))
        self._clock = clock

    def check(self, device: Device) -> DeviceHealthOutcome:
        if device.id is None:
            raise ValueError("A persisted device is required for a health check.")

        adapter = self._adapters(device)
        online = False
        detail: str | None = None
        try:
            adapter.open()
            # A TCP handshake is not enough: prove the API session works.
            adapter.identity()
            online = True
        except DeviceError as exc:
            detail = str(exc) or type(exc).__name__
        finally:
            adapter.close()

        checked_at = self._clock()
        if online:
            self._status.mark_reachable(device.id, checked_at)
            self._safe_reset(device.id)
            failures = 0
        else:
            self._status.mark_unreachable(device.id, checked_at)
            failures = self._safe_increment(device.id)

        return DeviceHealthOutcome(
            device_id=device.id,
            host_ip=device.host_ip,
            online=online,
            status=ACTIVE if online else UNREACHABLE,
            detail=detail,
            checked_at=checked_at,
            consecutive_failures=failures,
            alert_threshold=self._alert_threshold,
        )

    # --------------------------------------------------------------- helper --
    def _safe_increment(self, device_id: int) -> int:
        try:
            return self._failures.increment(device_id, self._failure_ttl_seconds)
        except Exception:  # noqa: BLE001 - status must still be recorded
            logger.exception(
                "Could not record health failure for device %s", device_id
            )
            return 0

    def _safe_reset(self, device_id: int) -> None:
        try:
            self._failures.reset(device_id)
        except Exception:  # noqa: BLE001 - status is already recorded
            logger.exception(
                "Could not reset health failure counter for device %s", device_id
            )
