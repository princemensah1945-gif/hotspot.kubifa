"""Health checks for downstream infrastructure devices.

Pingable devices are tested with `/ping` executed *by their parent MikroTik
router*, so private LAN addresses are reachable even when the backend container
cannot route to the branch LAN. Unmanaged switches have no IP and inherit the
online state of their parent device.

A device must fail several consecutive sweeps before it is marked `OFFLINE`
and allowed to raise an alert. If the parent router itself is offline, children
are marked `UNKNOWN` (unverified) instead of being blamed for the outage.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable, Protocol

from app.devices.domain.entities.device import ACTIVE, Device
from app.devices.domain.entities.infrastructure_device import (
    OFFLINE,
    ONLINE,
    UNKNOWN,
    InfrastructureDevice,
)
from app.devices.domain.exceptions import DeviceError
from app.devices.domain.repositories.device_failure_counter import (
    DeviceFailureCounter,
)
from app.devices.domain.repositories.infrastructure_device_repository import (
    InfrastructureDeviceRepository,
)
from app.shared.clock import utcnow

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory

logger = logging.getLogger(__name__)

_DURATION_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(ms|us|µs|s)", re.IGNORECASE)


class _PingAdapter(Protocol):
    def open(self) -> None: ...

    def close(self) -> None: ...

    def ping(self, address: str, count: int) -> dict[str, Any]: ...


class _LocalFailureCounter:
    """Fallback when a caller does not inject the Redis counter."""

    def __init__(self) -> None:
        self._counts: dict[int, int] = {}

    def increment(self, device_id: int, ttl_seconds: int) -> int:
        self._counts[device_id] = self._counts.get(device_id, 0) + 1
        return self._counts[device_id]

    def reset(self, device_id: int) -> None:
        self._counts.pop(device_id, None)


@dataclass(frozen=True, slots=True)
class InfrastructureHealthOutcome:
    device_id: int
    branch_id: int
    branch_name: str | None
    name: str
    device_type_label: str
    static_ip: str | None
    online: bool
    status: str
    previous_status: str
    transitioned: bool
    consecutive_failures: int
    alert_threshold: int
    latency_ms: int | None
    detail: str | None

    @property
    def should_alert(self) -> bool:
        return (
            self.status == OFFLINE
            and self.consecutive_failures >= self.alert_threshold
        )


class InfrastructureHealthService:
    _MIN_PING_COUNT = 3

    def __init__(
        self,
        *,
        repository: InfrastructureDeviceRepository,
        adapters: "AdapterFactory",
        routers_by_id: dict[int, Device],
        router_online: dict[int, bool],
        failures: DeviceFailureCounter | None = None,
        alert_threshold: int = 3,
        failure_ttl_seconds: int = 900,
        ping_count: int = 3,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._repository = repository
        self._adapters = adapters
        self._routers_by_id = routers_by_id
        self._router_online = router_online
        self._failures = failures or _LocalFailureCounter()
        self._alert_threshold = max(1, int(alert_threshold))
        self._failure_ttl_seconds = max(1, int(failure_ttl_seconds))
        # One sweep must send more than a single packet; the counter then
        # requires several failed sweeps before the device becomes OFFLINE.
        self._ping_count = max(self._MIN_PING_COUNT, int(ping_count))
        self._clock = clock

    def check_all(
        self, devices: list[InfrastructureDevice]
    ) -> list[InfrastructureHealthOutcome]:
        by_id = {device.id: device for device in devices if device.id is not None}
        ordered = _order_parent_first(devices)
        status_by_infra_id: dict[int, str] = {}
        adapter_cache: dict[int, tuple[_PingAdapter | None, bool, str | None]] = {}
        outcomes: list[InfrastructureHealthOutcome] = []

        try:
            for device in ordered:
                if device.id is None:
                    continue
                parent_online, root_router = self._parent_context(
                    device, by_id, status_by_infra_id
                )

                latency_ms: int | None = None
                detail: str | None = None
                previous_status = device.status
                consecutive_failures = 0

                if root_router is None:
                    # We cannot verify a child without knowing/being able to
                    # reach its parent router. Do not blame the child.
                    online = False
                    new_status = UNKNOWN
                    detail = "No parent router is configured; status is unverified."
                    self._safe_reset(device.id)
                elif not self._router_is_online(root_router):
                    online = False
                    new_status = UNKNOWN
                    detail = (
                        "Parent MikroTik router is offline; child status is "
                        "unverified."
                    )
                    self._safe_reset(device.id)
                elif device.is_unmanaged:
                    # No IP/API means no telemetry. The parent router's health
                    # does not prove the switch's uplink cable is connected.
                    online = False
                    new_status = UNKNOWN
                    detail = (
                        "No telemetry (unmanaged switch); parent router is "
                        "online."
                        if parent_online
                        else "No telemetry (unmanaged switch); parent router is "
                        "not verified online."
                    )
                    self._safe_reset(device.id)
                elif not device.static_ip:
                    online = False
                    detail = "No static IP configured."
                    consecutive_failures = self._safe_increment(device.id)
                    new_status = (
                        OFFLINE
                        if consecutive_failures >= self._alert_threshold
                        or previous_status == OFFLINE
                        else UNKNOWN
                    )
                else:
                    online, latency_ms, detail = self._ping_via_router(
                        root_router, device.static_ip, adapter_cache
                    )
                    if online:
                        new_status = ONLINE
                        self._safe_reset(device.id)
                    else:
                        consecutive_failures = self._safe_increment(device.id)
                        if (
                            consecutive_failures >= self._alert_threshold
                            or previous_status == OFFLINE
                        ):
                            new_status = OFFLINE
                        else:
                            new_status = UNKNOWN
                            detail = (
                                f"{detail or 'Ping failed'}; failure "
                                f"{consecutive_failures}/{self._alert_threshold}, "
                                "status is unverified."
                            )

                checked_at = self._clock()
                updated = replace(
                    device,
                    status=new_status,
                    latency_ms=latency_ms,
                    last_check=checked_at,
                )
                self._repository.update(updated)
                status_by_infra_id[device.id] = new_status
                outcomes.append(
                    InfrastructureHealthOutcome(
                        device_id=device.id,
                        branch_id=device.branch_id,
                        branch_name=device.branch_name,
                        name=device.name,
                        device_type_label=device.device_type_label,
                        static_ip=device.static_ip,
                        online=online,
                        status=new_status,
                        previous_status=previous_status,
                        transitioned=previous_status != new_status,
                        consecutive_failures=consecutive_failures,
                        alert_threshold=self._alert_threshold,
                        latency_ms=latency_ms,
                        detail=detail,
                    )
                )
        finally:
            for adapter, opened, _detail in adapter_cache.values():
                if adapter is not None and opened:
                    try:
                        adapter.close()
                    except Exception:  # noqa: BLE001 - closing must not mask results
                        pass

        return outcomes

    # ------------------------------------------------------------- helpers --
    def _router_is_online(self, router: Device | None) -> bool:
        if router is None:
            return False
        if router.id is not None and router.id in self._router_online:
            return bool(self._router_online[router.id])
        return router.status == ACTIVE

    def _safe_increment(self, device_id: int) -> int:
        try:
            return self._failures.increment(
                device_id, self._failure_ttl_seconds
            )
        except Exception:  # noqa: BLE001 - status must still be recorded
            logger.exception(
                "Could not record infrastructure health failure for %s",
                device_id,
            )
            return 0

    def _safe_reset(self, device_id: int) -> None:
        try:
            self._failures.reset(device_id)
        except Exception:  # noqa: BLE001 - status is already recorded
            logger.exception(
                "Could not reset infrastructure health failure counter for %s",
                device_id,
            )

    def _parent_context(
        self,
        device: InfrastructureDevice,
        by_id: dict[int | None, InfrastructureDevice],
        status_by_infra_id: dict[int, str],
    ) -> tuple[bool, Device | None]:
        if device.parent_router_id is not None:
            router = self._routers_by_id.get(device.parent_router_id)
            return self._router_is_online(router), router

        parent_id = device.parent_infra_device_id
        if parent_id is None:
            return False, None
        parent = by_id.get(parent_id)
        if parent is None:
            return False, None
        parent_status = status_by_infra_id.get(parent_id, parent.status)
        return parent_status == ONLINE, self._find_root_router(parent, by_id)

    def _find_root_router(
        self,
        device: InfrastructureDevice | None,
        by_id: dict[int | None, InfrastructureDevice],
    ) -> Device | None:
        visited: set[int] = set()
        current = device
        while current is not None:
            if current.parent_router_id is not None:
                return self._routers_by_id.get(current.parent_router_id)
            parent_id = current.parent_infra_device_id
            if parent_id is None or parent_id in visited:
                return None
            visited.add(parent_id)
            current = by_id.get(parent_id)
        return None

    def _ping_via_router(
        self,
        router: Device,
        address: str,
        cache: dict[int, tuple[_PingAdapter | None, bool, str | None]],
    ) -> tuple[bool, int | None, str | None]:
        if router.id is None:
            return False, None, "Parent router is not persisted."
        entry = cache.get(router.id)
        if entry is None:
            adapter = self._adapters(router)
            try:
                adapter.open()
            except DeviceError as exc:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
                detail = str(exc) or type(exc).__name__
                cache[router.id] = (None, False, detail)
                entry = cache[router.id]
            else:
                cache[router.id] = (adapter, True, None)
                entry = cache[router.id]
        adapter, opened, failure = entry
        if not opened or adapter is None:
            return False, None, failure or "Parent router API is unavailable."

        try:
            result = adapter.ping(address, self._ping_count)
        except DeviceError as exc:
            return False, None, str(exc) or type(exc).__name__
        except Exception as exc:  # noqa: BLE001 - one device must not break sweep
            logger.exception("Ping via router failed for %s", address)
            return False, None, str(exc)

        online = _ping_succeeded(result)
        latency = None
        if online:
            latency = _parse_duration_ms(
                result.get("avg-rtt")
                or result.get("avg_rtt")
                or result.get("time")
            )
        detail = (
            f"Ping via {router.host_ip}: {'reply' if online else 'no reply'}"
        )
        return online, latency, detail


def _order_parent_first(
    devices: list[InfrastructureDevice],
) -> list[InfrastructureDevice]:
    by_id = {device.id: device for device in devices if device.id is not None}
    ordered: list[InfrastructureDevice] = []
    done: set[int] = set()
    visiting: set[int] = set()

    def visit(device: InfrastructureDevice) -> None:
        if device.id is None or device.id in done or device.id in visiting:
            return
        visiting.add(device.id)
        parent_id = device.parent_infra_device_id
        if parent_id is not None and parent_id in by_id:
            visit(by_id[parent_id])
        visiting.discard(device.id)
        done.add(device.id)
        ordered.append(device)

    for device in devices:
        visit(device)
    return ordered


def _ping_succeeded(result: dict[str, Any] | None) -> bool:
    if not isinstance(result, dict):
        return False
    received = _to_int(result.get("received"))
    if received is not None:
        return received > 0
    status = str(result.get("status") or "").strip().lower()
    if status in {"success", "ok", "reply"}:
        return True
    return bool(result.get("time"))


def _to_int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _parse_duration_ms(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return max(0, int(round(float(value))))
    text = str(value).strip()
    if not text:
        return None
    matches = _DURATION_RE.findall(text)
    if not matches:
        try:
            return max(0, int(round(float(text))))
        except ValueError:
            return None
    total = 0.0
    for amount, unit in matches:
        numeric = float(amount)
        lowered = unit.lower()
        if lowered == "s":
            total += numeric * 1000
        elif lowered == "ms":
            total += numeric
        else:  # us / µs
            total += numeric / 1000
    return max(0, int(round(total)))
