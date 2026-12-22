"""ProbeDevice use case - run the 7-step gate and persist its outcome.

This is the only place that turns a `HealthReport` into device state, so
create/edit can reuse `apply_report_to_device` without duplicating the rules.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.devices.application.dto import (
    DeviceDTO,
    HealthReportDTO,
    ProbeResultDTO,
)
from app.devices.domain.entities.device import Device, RADIUS_REGISTERED
from app.devices.domain.entities.nas_client import NasClient
from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.nas_repository import NasRepository
from app.devices.domain.services.health_service import (
    STEP_HOTSPOT_DISCOVERY,
    STEP_LAN_DISCOVERY,
    STEP_SERVICE_CHECK,
    HealthReport,
    HealthService,
    HealthStep,
)


@dataclass(frozen=True, slots=True)
class ProbeDeviceCommand:
    device_id: int
    # Self-heal a missing/outdated `nas` row as part of the probe.
    resync_nas: bool = True


class ProbeDeviceHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        nas_repository: NasRepository,
        health_service: HealthService,
    ) -> None:
        self._devices = device_repository
        self._nas = nas_repository
        self._health = health_service

    def handle(self, command: ProbeDeviceCommand) -> ProbeResultDTO:
        device = self._devices.get(command.device_id)
        if device is None:
            raise DeviceNotFound()

        report = self._health.run(device)
        apply_report_to_device(device, report)

        if command.resync_nas and device.nas_secret:
            self._sync_nas(device, report)

        stored = self._devices.update(device)
        return ProbeResultDTO(
            report=HealthReportDTO.from_report(report),
            device=DeviceDTO.from_entity(stored),
        )

    def _sync_nas(self, device: Device, report: HealthReport) -> None:
        """Re-register when step 6 found nothing or a stale secret."""
        if report.radius_status == RADIUS_REGISTERED:
            return
        stale_address = report.nasname
        previous = (
            stale_address
            if stale_address and stale_address != device.nas_address
            else None
        )
        self._nas.upsert(NasClient.for_device(device), previous_address=previous)
        device.record_radius_status(RADIUS_REGISTERED)


def apply_report_to_device(device: Device, report: HealthReport) -> None:
    """Copy a report onto the entity (no persistence, no I/O).

    A discovery step only replaces the stored snapshot when it actually ran.
    Steps 3-5 are reported as `skipped` (or carry no data at all) when the
    transport drops before them; treating that as "the router has nothing"
    used to erase a good LAN/HOT snapshot - the Devices table then showed
    `LAN=- HOT=-` right after a probe that never read `/ip/address`.
    """
    lan = report.step(STEP_LAN_DISCOVERY)
    hotspot = report.step(STEP_HOTSPOT_DISCOVERY)
    services = report.step(STEP_SERVICE_CHECK)

    device.apply_discovery(
        lan_ips=(
            report.lan_ips if _was_read(lan, "addresses") else device.discovered_lan_ips
        ),
        hotspot_addresses=(
            report.hotspot_addresses
            if _was_read(hotspot, "addresses")
            else device.discovered_hotspot_addresses
        ),
        services=(
            report.services
            if _was_read(services, "services")
            else device.discovered_services
        ),
        hotspot_subnets=(
            report.hotspot_subnets
            if _was_read(hotspot, "subnets")
            else device.discovered_hotspot_subnets
        ),
    )
    device.set_os_version(report.os_version)
    device.mark_checked(report.status, report.checked_at)
    device.record_radius_status(report.radius_status)


def _was_read(hop: HealthStep | None, field: str) -> bool:
    """True only when `hop` executed and really reported `field`.

    `skipped` steps exist for every number the gate never reached, and a step
    that raised carries `{}`. Neither may be mistaken for a reading.
    """
    if hop is None or hop.data.get("skipped"):
        return False
    return field in hop.data

