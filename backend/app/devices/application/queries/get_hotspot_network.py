"""Hotspot & Network query - servers, pools, leases and walled garden.

One adapter session, four menus. Nothing is written: this is a read-only view of
the router's hotspot configuration.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable

from app.devices.application.dto import (
    DhcpLeaseDTO,
    HotspotNetworkDTO,
    HotspotServerDTO,
    IpPoolDTO,
    WalledGardenDTO,
)
from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.shared.clock import utcnow

if TYPE_CHECKING:  # typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory


@dataclass(frozen=True, slots=True)
class GetHotspotNetworkQuery:
    device_id: int


class GetHotspotNetworkHandler:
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

    def handle(self, query: GetHotspotNetworkQuery) -> HotspotNetworkDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            servers = adapter.list_hotspots()
            pools = adapter.list_ip_pools()
            leases = adapter.list_dhcp_leases()
            walled_garden = adapter.list_walled_garden()
        finally:
            try:
                adapter.close()
            except Exception:  # noqa: BLE001 - never mask the result
                pass

        return HotspotNetworkDTO(
            device_id=device.id or query.device_id,
            host_ip=device.host_ip,
            fetched_at=self._clock(),
            servers=[_to_server(row) for row in servers],
            pools=[_to_pool(row) for row in pools],
            leases=[_to_lease(row) for row in leases],
            walled_garden=[WalledGardenDTO.from_router(row) for row in walled_garden],
        )


def _to_server(row: dict[str, Any]) -> HotspotServerDTO:
    disabled = _flag(row.get("disabled")) or _flag(row.get("invalid"))
    return HotspotServerDTO(
        name=str(row.get("name") or ""),
        interface=_text(row.get("interface")),
        profile=_text(row.get("profile")),
        address_pool=_text(row.get("address-pool")),
        idle_timeout=_text(row.get("idle-timeout")),
        status="DISABLED" if disabled else "ACTIVE",
    )


def _to_pool(row: dict[str, Any]) -> IpPoolDTO:
    return IpPoolDTO(
        name=str(row.get("name") or ""),
        ranges=_text(row.get("ranges")),
        comment=_text(row.get("comment")),
    )


def _to_lease(row: dict[str, Any]) -> DhcpLeaseDTO:
    return DhcpLeaseDTO(
        address=_text(row.get("address")) or _text(row.get("active-address")),
        mac_address=_text(row.get("mac-address")),
        host_name=_text(row.get("host-name")),
        server=_text(row.get("server")),
        status=_text(row.get("status")),
        last_seen=_text(row.get("last-seen")),
    )


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "yes", "1"}


def _text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None
