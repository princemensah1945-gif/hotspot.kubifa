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
import time
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable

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
    latency_ms: int | None = None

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
        ping_target: str = "8.8.8.8",
        ping_count: int = 3,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._adapters = adapters
        self._status = status_writer
        self._failures = failures
        self._alert_threshold = max(1, int(alert_threshold))
        self._failure_ttl_seconds = max(1, int(failure_ttl_seconds))
        self._ping_target = ping_target.strip() or "8.8.8.8"
        self._ping_count = max(3, int(ping_count))
        self._clock = clock

    def check(self, device: Device) -> DeviceHealthOutcome:
        if device.id is None:
            raise ValueError("A persisted device is required for a health check.")

        adapter = self._adapters(device)
        online = False
        detail: str | None = None
        latency_ms: int | None = None
        started = time.perf_counter()
        try:
            adapter.open()
            # A TCP handshake/API login is not enough: prove the router can
            # actually serve hotspot clients and reach the internet.
            adapter.identity()
            failure = self._runtime_failure(adapter)
            if failure is None:
                online = True
                latency_ms = max(
                    0, int(round((time.perf_counter() - started) * 1000))
                )
            else:
                detail = failure
        except DeviceError as exc:
            detail = str(exc) or type(exc).__name__
        except Exception as exc:  # noqa: BLE001 - health checks must not crash the fleet sweep
            logger.exception("Unexpected health check failure for %s", device.host_ip)
            detail = str(exc) or type(exc).__name__
        finally:
            try:
                adapter.close()
            except Exception:  # noqa: BLE001 - close must never mask the result
                pass

        checked_at = self._clock()
        if online:
            try:
                self._status.mark_reachable(
                    device.id, checked_at, latency_ms=latency_ms
                )
            except TypeError:
                # Backwards-compatible with lightweight test doubles.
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
            latency_ms=latency_ms,
        )

    # --------------------------------------------------------------- helper --
    def _runtime_failure(self, adapter: Any) -> str | None:
        """Return why the router is not serving customers, or None if healthy."""
        hotspots = [
            row
            for row in adapter.list_hotspots()
            if not _flag(row.get("disabled")) and not _flag(row.get("invalid"))
        ]
        if not hotspots:
            return "Router has no enabled hotspot server."

        interfaces = adapter.list_interfaces()
        by_name = {
            str(row.get("name") or "").strip(): row
            for row in interfaces
            if str(row.get("name") or "").strip()
        }
        hotspot_interfaces = [
            str(row.get("interface") or "").strip()
            for row in hotspots
            if str(row.get("interface") or "").strip()
        ]
        if hotspot_interfaces:
            for name in dict.fromkeys(hotspot_interfaces):
                interface = by_name.get(name)
                if interface is None:
                    return f"Hotspot interface '{name}' was not found."
                if _flag(interface.get("disabled")):
                    return f"Hotspot interface '{name}' is disabled."
                if not _flag(interface.get("running")):
                    return f"Hotspot interface '{name}' is not running."
        elif not any(
            not _flag(row.get("disabled"))
            and _flag(row.get("running"))
            for row in interfaces
        ):
            return "Router has no running interface for the hotspot."

        routes = adapter.list_routes()
        if not any(_is_active_default_route(row) for row in routes):
            return "Router has no active default route."

        if not _ping_succeeded(
            adapter.ping(self._ping_target, self._ping_count)
        ):
            return (
                f"Router cannot reach upstream target {self._ping_target}."
            )
        return None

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


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "yes", "1", "up", "running"}


def _is_active_default_route(row: dict[str, Any]) -> bool:
    if _flag(row.get("disabled")):
        return False
    dst = str(row.get("dst-address") or "").strip()
    if dst not in {"0.0.0.0/0", "0.0.0.0"}:
        return False
    if "active" in row:
        return _flag(row.get("active"))
    return True


def _ping_succeeded(result: Any) -> bool:
    if not isinstance(result, dict):
        return False
    received = result.get("received")
    try:
        if received is not None:
            return int(str(received).strip()) > 0
    except (TypeError, ValueError):
        pass
    status = str(result.get("status") or "").strip().lower()
    if status in {"success", "ok", "reply"}:
        return True
    return bool(result.get("time"))
