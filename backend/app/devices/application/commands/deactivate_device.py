"""Device lifecycle: deactivate and delete.

Deactivation keeps the `nas` row: RADIUS must keep accepting the router's
accounting packets while an admin is reconfiguring it. Deletion removes the row
because FreeRADIUS would otherwise keep sharing a secret with a router the
dashboard no longer knows about.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.devices.application.dto import DeviceDTO
from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.nas_repository import NasRepository


@dataclass(frozen=True, slots=True)
class DeactivateDeviceCommand:
    device_id: int


class DeactivateDeviceHandler:
    def __init__(self, *, device_repository: DeviceRepository) -> None:
        self._devices = device_repository

    def handle(self, command: DeactivateDeviceCommand) -> DeviceDTO:
        device = self._devices.get(command.device_id)
        if device is None:
            raise DeviceNotFound()
        device.deactivate()
        return DeviceDTO.from_entity(self._devices.update(device))


@dataclass(frozen=True, slots=True)
class DeleteDeviceCommand:
    device_id: int


class DeleteDeviceHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        nas_repository: NasRepository,
    ) -> None:
        self._devices = device_repository
        self._nas = nas_repository

    def handle(self, command: DeleteDeviceCommand) -> None:
        device = self._devices.get(command.device_id)
        if device is None:
            raise DeviceNotFound()

        # Remove every address the row could have been keyed by, so a router
        # re-registered under a different IP cannot inherit the old secret.
        for address in device.radius_candidates:
            self._nas.delete(address)
        self._devices.delete(command.device_id)
