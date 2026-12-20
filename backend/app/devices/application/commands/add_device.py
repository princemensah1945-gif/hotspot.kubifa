"""AddDevice / TestConnection use cases.

`POST /devices/test-connection` runs the same 7-step gate against credentials
that are not saved yet, so an admin can validate them before creating the
device. `POST /devices` then creates the row *and* the FreeRADIUS `nas` entry;
both happen in the caller's transaction, so a device can never exist without
its NAS registration.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.devices.application.commands.probe_device import apply_report_to_device
from app.devices.application.dto import DeviceDTO, HealthReportDTO
from app.devices.domain.entities.device import (
    INACTIVE,
    PROTOCOL_DEFAULT_PORTS,
    RADIUS_REGISTERED,
    Device,
)
from app.devices.domain.entities.nas_client import NasClient
from app.devices.domain.exceptions import (
    DeviceHostAlreadyRegistered,
    InvalidDevice,
)
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.nas_repository import NasRepository
from app.devices.domain.services.health_service import HealthService


@dataclass(frozen=True, slots=True)
class AddDeviceCommand:
    branch_id: int
    host_ip: str
    username: str
    password: str
    api_port: int = PROTOCOL_DEFAULT_PORTS["binary"]
    protocol: str = "binary"
    capacity: int | None = None
    # Overrides the RADIUS_SHARED_SECRET default when the router uses its own.
    nas_secret: str | None = None
    branch_name: str | None = None
    # Run the gate before saving so the list shows a real status immediately.
    probe: bool = True


class AddDeviceHandler:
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
        self._default_nas_secret = default_nas_secret

    def handle(self, command: AddDeviceCommand) -> DeviceDTO:
        secret = (command.nas_secret or self._default_nas_secret or "").strip()
        if not secret:
            raise InvalidDevice(
                "A RADIUS shared secret is required: set RADIUS_SHARED_SECRET or "
                "send `nas_secret` for this device."
            )

        # One router per IP address, globally. Checked before the 7-step probe
        # so the admin gets a 409 straight away instead of a database error
        # after a slow health check. `uq_devices_host_ip` is the final guard.
        if self._devices.get_by_host(command.host_ip) is not None:
            raise DeviceHostAlreadyRegistered()

        device = Device(
            id=None,
            branch_id=command.branch_id,
            host_ip=command.host_ip,
            username=command.username,
            password=command.password,
            api_port=command.api_port,
            protocol=command.protocol,
            capacity=command.capacity,
            nas_secret=secret,
            status=INACTIVE,
            branch_name=command.branch_name,
        )

        if command.probe:
            apply_report_to_device(device, self._health.run(device))

        stored = self._devices.add(device)
        self._nas.upsert(NasClient.for_device(stored))
        stored.record_radius_status(RADIUS_REGISTERED)
        return DeviceDTO.from_entity(self._devices.update(stored))


@dataclass(frozen=True, slots=True)
class TestConnectionCommand:
    host_ip: str
    username: str
    password: str
    api_port: int = PROTOCOL_DEFAULT_PORTS["binary"]
    protocol: str = "binary"
    nas_secret: str | None = None
    branch_id: int | None = None
    branch_name: str | None = None


class TestConnectionHandler:
    """Credential check + discovery without touching the database."""

    def __init__(
        self, *, health_service: HealthService, default_nas_secret: str = ""
    ) -> None:
        self._health = health_service
        self._default_nas_secret = default_nas_secret

    def handle(self, command: TestConnectionCommand) -> HealthReportDTO:
        device = Device(
            id=None,
            branch_id=command.branch_id or 0,
            host_ip=command.host_ip,
            username=command.username,
            password=command.password,
            api_port=command.api_port,
            protocol=command.protocol,
            nas_secret=(command.nas_secret or self._default_nas_secret or "").strip(),
            status=INACTIVE,
            branch_name=command.branch_name,
        )
        return HealthReportDTO.from_report(self._health.run(device))
