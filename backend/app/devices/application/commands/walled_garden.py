"""Walled Garden rules: list, add and delete on the router.

Adding a rule is an API write, not a database change: the walled garden is
RouterOS state. The dashboard therefore reads it back from the router after a
successful write instead of caching it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Callable

from app.devices.application.dto import WalledGardenDTO, WalledGardenListDTO
from app.devices.domain.exceptions import (
    DeviceApiError,
    DeviceNotFound,
    InvalidDevice,
)
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.shared.clock import utcnow

if TYPE_CHECKING:  # typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory


@dataclass(frozen=True, slots=True)
class ListWalledGardenQuery:
    device_id: int


class ListWalledGardenHandler:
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

    def handle(self, query: ListWalledGardenQuery) -> WalledGardenListDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            rows = adapter.list_walled_garden()
        finally:
            _close_quietly(adapter)

        return WalledGardenListDTO(
            device_id=device.id or query.device_id,
            host_ip=device.host_ip,
            fetched_at=self._clock(),
            entries=[WalledGardenDTO.from_router(row) for row in rows],
        )


@dataclass(frozen=True, slots=True)
class AddWalledGardenRuleCommand:
    device_id: int
    #: Domain or wildcard (`*.example.com`).
    dst_host: str | None = None
    #: IP or subnet, when the rule targets an address instead of a host.
    dst_address: str | None = None
    dst_port: str | None = None
    path: str | None = None
    action: str = "allow"
    comment: str | None = None


class AddWalledGardenRuleHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        adapter_factory: "AdapterFactory",
    ) -> None:
        self._devices = device_repository
        self._adapter_factory = adapter_factory

    def handle(self, command: AddWalledGardenRuleCommand) -> WalledGardenDTO:
        host = (command.dst_host or "").strip()
        address = (command.dst_address or "").strip()
        if not host and not address:
            raise InvalidDevice(
                "A walled-garden rule needs a destination host or address."
            )

        action = (command.action or "allow").strip().lower()
        if action not in {"allow", "deny"}:
            raise InvalidDevice("Action must be `allow` or `deny`.")

        device = self._devices.get(command.device_id)
        if device is None:
            raise DeviceNotFound()

        # RouterOS accepts `allow` / `deny` in both REST and the binary API.
        params: dict[str, str] = {"action": "allow" if action == "allow" else "deny"}
        if host:
            params["dst-host"] = host
        if address:
            params["dst-address"] = address
        for key, value in (
            ("dst-port", command.dst_port),
            ("path", command.path),
            ("comment", command.comment),
        ):
            cleaned = (value or "").strip()
            if cleaned:
                params[key] = cleaned

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            created = adapter.add_walled_garden_rule(params)
            rule_id = str(created.get(".id") or "")
            if rule_id:
                # `/add` echoes only the id; read the row back so the response
                # carries the destination/comment the UI expects.
                for row in adapter.list_walled_garden():
                    if str(row.get(".id") or "") == rule_id:
                        created = row
                        break
        finally:
            _close_quietly(adapter)

        if not created:
            raise DeviceApiError("The router did not confirm the new rule.")
        return WalledGardenDTO.from_router(created)


@dataclass(frozen=True, slots=True)
class DeleteWalledGardenRuleCommand:
    device_id: int
    rule_id: str


class DeleteWalledGardenRuleHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        adapter_factory: "AdapterFactory",
    ) -> None:
        self._devices = device_repository
        self._adapter_factory = adapter_factory

    def handle(self, command: DeleteWalledGardenRuleCommand) -> None:
        rule_id = (command.rule_id or "").strip()
        if not rule_id:
            raise InvalidDevice("A rule id is required.")

        device = self._devices.get(command.device_id)
        if device is None:
            raise DeviceNotFound()

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            adapter.remove_walled_garden_rule(rule_id)
        finally:
            _close_quietly(adapter)


def _close_quietly(adapter: object) -> None:
    close = getattr(adapter, "close", None)
    if close is None:
        return
    try:
        close()
    except Exception:  # noqa: BLE001 - closing must never mask the result
        pass
