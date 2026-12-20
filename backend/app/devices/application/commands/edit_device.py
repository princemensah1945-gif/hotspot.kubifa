"""EditDevice use case.

Editing a device is also a `nas` table migration: the RADIUS row follows the
device's address and secret, and a renamed host never leaves an orphan behind.
Re-running the gate is optional - a pure metadata edit (capacity, branch) must
not require the router to be online.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.devices.application.commands.probe_device import apply_report_to_device
from app.devices.application.dto import DeviceDTO
from app.devices.domain.entities.device import RADIUS_REGISTERED, Device
from app.devices.domain.entities.nas_client import NasClient
from app.devices.domain.exceptions import (
    DeviceHostAlreadyRegistered,
    DeviceNotFound,
)
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.nas_repository import NasRepository
from app.devices.domain.services.health_service import HealthService


@dataclass(frozen=True, slots=True)
class EditDeviceCommand:
    device_id: int
    branch_id: int | None = None
    host_ip: str | None = None
    api_port: int | None = None
    protocol: str | None = None
    username: str | None = None
    password: str | None = None
    capacity: int | None = None
    nas_secret: str | None = None
    branch_name: str | None = None
    # Re-probe after saving (needed when the address or credentials changed).
    probe: bool = False


class EditDeviceHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        nas_repository: NasRepository,
        health_service: HealthService,
        default_nas_secret: str = "",
    ) -> None:
        self._devices = device_repository
        self._nas = nas_repository
        self._health = health_service
        #: RADIUS_SHARED_SECRET - used when the form sends a blank secret.
        self._default_nas_secret = (default_nas_secret or "").strip()

    def handle(self, command: EditDeviceCommand) -> DeviceDTO:
        device = self._devices.get(command.device_id)
        if device is None:
            raise DeviceNotFound()

        # One router per IP address, globally. Reject a move onto another
        # device's address BEFORE the `nas` row is renamed, so a failed edit
        # never leaves the RADIUS mirror pointing at a shared address.
        if command.host_ip is not None:
            existing = self._devices.get_by_host(command.host_ip.strip())
            if existing is not None and existing.id != device.id:
                raise DeviceHostAlreadyRegistered()

        previous_address = device.nas_address
        # A blank secret means "use RADIUS_SHARED_SECRET"; if no default is
        # configured, keep the current value instead of erasing it.
        nas_secret: str | None = None
        if command.nas_secret is not None:
            requested = (command.nas_secret or "").strip()
            nas_secret = requested or self._default_nas_secret or None

        changes = {
            field: value
            for field, value in {
                "branch_id": command.branch_id,
                "host_ip": command.host_ip,
                "api_port": command.api_port,
                "protocol": command.protocol,
                "username": command.username,
                "password": command.password,
                "capacity": command.capacity,
                "nas_secret": nas_secret,
                "branch_name": command.branch_name or device.branch_name,
            }.items()
            if value is not None
        }
        if not changes:
            return DeviceDTO.from_entity(device)

        device = device.change(**changes)
        # The stored verdict is left untouched on purpose: a metadata edit must
        # not silently flip a working router to INACTIVE. Callers that changed
        # connectivity fields pass `probe=True` for a fresh verdict.

        if command.probe:
            apply_report_to_device(device, self._health.run(device))

        self._sync_nas(device, previous_address)
        return DeviceDTO.from_entity(self._devices.update(device))

    def _sync_nas(self, device: Device, previous_address: str) -> None:
        self._nas.upsert(
            NasClient.for_device(device),
            previous_address=previous_address
            if previous_address != device.nas_address
            else None,
        )
        device.record_radius_status(RADIUS_REGISTERED)
