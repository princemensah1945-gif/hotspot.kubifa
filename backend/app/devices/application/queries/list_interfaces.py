"""Interfaces query - `/interface` merged with `/ip/address`."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable

from app.devices.application.dto import DeviceInterfacesDTO, InterfaceDTO
from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.shared.clock import utcnow

if TYPE_CHECKING:  # typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory


@dataclass(frozen=True, slots=True)
class ListInterfacesQuery:
    device_id: int


class ListInterfacesHandler:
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

    def handle(self, query: ListInterfacesQuery) -> DeviceInterfacesDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            rows = adapter.list_interfaces()
            addresses = adapter.list_ip_addresses()
        finally:
            try:
                adapter.close()
            except Exception:  # noqa: BLE001 - never mask the result
                pass

        by_interface: dict[str, list[str]] = {}
        for row in addresses:
            interface = str(row.get("interface") or "")
            address = str(row.get("address") or "").strip()
            if interface and address:
                by_interface.setdefault(interface, []).append(address)

        interfaces = [
            _to_interface(row, by_interface.get(str(row.get("name") or ""), []))
            for row in rows
        ]
        interfaces.sort(key=lambda item: _sort_key(item.name))

        return DeviceInterfacesDTO(
            device_id=device.id or query.device_id,
            host_ip=device.host_ip,
            fetched_at=self._clock(),
            total=len(interfaces),
            interfaces=interfaces,
        )


def _to_interface(row: dict[str, Any], addresses: list[str]) -> InterfaceDTO:
    return InterfaceDTO(
        name=str(row.get("name") or ""),
        type=str(row.get("type") or "ether"),
        running=_flag(row.get("running")),
        disabled=_flag(row.get("disabled")),
        mac_address=_text(row.get("mac-address")),
        mtu=_int(row.get("mtu") or row.get("actual-mtu")),
        speed=_text(row.get("speed")),
        rx_bytes=_int(row.get("rx-byte")),
        tx_bytes=_int(row.get("tx-byte")),
        addresses=addresses,
    )


def _sort_key(name: str) -> tuple[str, int, str]:
    """ether1 < ether2 < ... < wlan1 < vlans, without a natural-sort lib."""
    prefix = name.rstrip("0123456789") or name
    suffix = name[len(prefix) :]
    return prefix, int(suffix) if suffix.isdigit() else 999, name


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "yes", "1"}


def _text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None
