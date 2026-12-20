"""Wireless interfaces: list and enable/disable.

RouterOS exposes two menus depending on the installed package:

  * `/interface/wifi`     - RouterOS 7 wifi package (nested `channel`, `security`)
  * `/interface/wireless` - legacy wireless package (flat keys)

The query reads whichever exists and normalises both shapes into one DTO, so the
table does not care. The toggle writes `/interface/set disabled=...`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable

from app.devices.application.dto import (
    WirelessInterfaceDTO,
    WirelessListDTO,
)
from app.devices.domain.exceptions import DeviceNotFound, InvalidDevice
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.shared.clock import utcnow

if TYPE_CHECKING:  # typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory


@dataclass(frozen=True, slots=True)
class ListWirelessQuery:
    device_id: int


class ListWirelessHandler:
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

    def handle(self, query: ListWirelessQuery) -> WirelessListDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            rows = adapter.list_wireless()
        finally:
            _close_quietly(adapter)

        return WirelessListDTO(
            device_id=device.id or query.device_id,
            host_ip=device.host_ip,
            fetched_at=self._clock(),
            interfaces=[_to_interface(row) for row in rows],
        )


@dataclass(frozen=True, slots=True)
class SetWirelessEnabledCommand:
    device_id: int
    interface_id: str
    enabled: bool


class SetWirelessEnabledHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        adapter_factory: "AdapterFactory",
    ) -> None:
        self._devices = device_repository
        self._adapter_factory = adapter_factory

    def handle(self, command: SetWirelessEnabledCommand) -> None:
        interface_id = (command.interface_id or "").strip()
        if not interface_id:
            raise InvalidDevice("A wireless interface id is required.")

        device = self._devices.get(command.device_id)
        if device is None:
            raise DeviceNotFound()

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            adapter.set_interface_disabled(interface_id, not command.enabled)
        finally:
            _close_quietly(adapter)


def _to_interface(row: dict[str, Any]) -> WirelessInterfaceDTO:
    disabled = _flag(row.get("disabled"))
    security = _pick(row, "security-profile", "security.authentication-types")
    if security is None:
        profile = row.get("security")
        if isinstance(profile, dict):
            auth = profile.get("authentication-types")
            if isinstance(auth, list):
                security = ", ".join(str(item) for item in auth)
            elif auth:
                security = str(auth)

    return WirelessInterfaceDTO(
        id=_text(row.get(".id")),
        name=str(row.get("name") or ""),
        ssid=_text(row.get("ssid")),
        band=_pick(row, "band", "channel.band"),
        frequency=_pick(row, "frequency", "channel.frequency"),
        channel_width=_pick(row, "channel-width", "channel.width"),
        security_profile=security,
        tx_power=_pick(row, "tx-power", "tx-power-mode"),
        mode=_pick(row, "mode", "configuration.mode"),
        country=_text(row.get("country")),
        mac_address=_text(row.get("mac-address")),
        disabled=disabled,
        status="DISABLED" if disabled else "ACTIVE",
    )


def _pick(row: dict[str, Any], *paths: str) -> str | None:
    """Read the first present path, supporting `a.b` and `{"a": {"b": ...}}`."""
    for path in paths:
        value: Any = row.get(path)
        if value is None and "." in path:
            head, _, tail = path.partition(".")
            container = row.get(head)
            if isinstance(container, dict):
                value = container.get(tail)
        text = str(value or "").strip()
        if text:
            return text
    return None


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "yes", "1"}


def _text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _close_quietly(adapter: object) -> None:
    close = getattr(adapter, "close", None)
    if close is None:
        return
    try:
        close()
    except Exception:  # noqa: BLE001 - closing must never mask the result
        pass
