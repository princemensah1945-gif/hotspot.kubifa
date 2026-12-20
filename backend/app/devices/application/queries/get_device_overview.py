"""Overview query - one round trip to the router for the device header + grid."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable

from app.devices.application.dto import DeviceOverviewDTO
from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.shared.clock import utcnow

if TYPE_CHECKING:  # typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory


@dataclass(frozen=True, slots=True)
class GetDeviceOverviewQuery:
    device_id: int


class GetDeviceOverviewHandler:
    """Live router facts, combined with what the dashboard already stores."""

    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        adapter_factory: "AdapterFactory",
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._devices = device_repository
        self._adapter_factory = adapter_factory
        self._clock = clock

    def handle(self, query: GetDeviceOverviewQuery) -> DeviceOverviewDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            identity = adapter.identity() or {}
            sessions = adapter.list_active_sessions()
            hotspots = adapter.list_hotspots()
            ip_addresses = _optional(adapter.list_ip_addresses) or []
            ip_pools = _optional(adapter.list_ip_pools) or []
            license_level = _optional(adapter.license_level)
            clock = _optional(adapter.system_clock) or {}
        finally:
            try:
                adapter.close()
            except Exception:  # noqa: BLE001 - never mask the result
                pass

        return DeviceOverviewDTO(
            device_id=device.id or query.device_id,
            host_ip=device.host_ip,
            api_port=device.api_port,
            protocol=device.protocol,
            status=device.status,
            radius_status=device.radius_status,
            last_check=device.last_check,
            os_version=device.os_version or _text(identity.get("version")),
            identity=_text(identity.get("identity")),
            board_name=_text(identity.get("board-name")),
            architecture=_text(identity.get("architecture-name")),
            uptime=_text(identity.get("uptime")),
            cpu_load=_int(identity.get("cpu-load")),
            cpu_count=_int(identity.get("cpu-count")),
            cpu_frequency=_int(identity.get("cpu-frequency")),
            free_memory=_int(identity.get("free-memory")),
            total_memory=_int(identity.get("total-memory")),
            temperature=_int(identity.get("temperature")),
            active_sessions=len(sessions),
            capacity=device.capacity,
            hotspot_addresses=_hotspot_addresses(
                hotspots, ip_addresses, ip_pools,
                fallback=device.discovered_hotspot_addresses,
            ),
            license_level=license_level,
            clock_date=_text(clock.get("date")),
            clock_time=_text(clock.get("time")),
            time_zone=_text(clock.get("time-zone-name")),
            fetched_at=self._clock(),
        )


def _host(value: Any) -> str:
    return str(value or "").strip().split("/", 1)[0]


def _disabled(row: dict[str, Any]) -> bool:
    return str(row.get("disabled") or "").strip().lower() in {"true", "yes", "1"}


def _hotspot_addresses(
    hotspots: list[dict[str, Any]],
    ip_addresses: list[dict[str, Any]],
    ip_pools: list[dict[str, Any]],
    *,
    fallback: list[str],
) -> list[str]:
    """Resolve one address per enabled hotspot server.

    RouterOS' `/ip/hotspot` menu lists hotspot *servers* and a server row has
    no `address` property: the address is the one bound to its `interface`, or
    the first address of its `address-pool`. Without this the overview reported
    a configured hotspot as "0 hotspot".
    """
    interface_ips: dict[str, str] = {}
    for row in ip_addresses:
        if _disabled(row):
            continue
        name = str(row.get("interface") or "").strip()
        address = _host(row.get("address"))
        if name and address and name not in interface_ips:
            interface_ips[name] = address

    pool_ips: dict[str, str] = {}
    for row in ip_pools:
        name = str(row.get("name") or "").strip()
        address = _host(str(row.get("ranges") or "").split("-", 1)[0])
        if name and address and name not in pool_ips:
            pool_ips[name] = address

    resolved: list[str] = []
    for row in hotspots:
        if _disabled(row):
            continue
        address = (
            _host(row.get("address"))
            or interface_ips.get(str(row.get("interface") or "").strip(), "")
            or pool_ips.get(str(row.get("address-pool") or "").strip(), "")
        )
        if address and address not in resolved:
            resolved.append(address)

    return resolved or list(fallback)


def _text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _optional(call: Any) -> Any:
    """Run an optional router read; a missing menu must not fail the overview."""
    try:
        return call()
    except Exception:  # noqa: BLE001 - licence/clock are decorations
        return None
