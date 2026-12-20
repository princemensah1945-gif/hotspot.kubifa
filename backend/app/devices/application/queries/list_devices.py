"""ListDevices / GetDevice queries."""

from __future__ import annotations

from dataclasses import dataclass

from app.devices.application.dto import (
    DeviceDTO,
    DevicePage,
    DeviceSummaryDTO,
)
from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository

MAX_PAGE_SIZE = 200


@dataclass(frozen=True, slots=True)
class ListDevicesQuery:
    page: int = 1
    page_size: int = 50
    branch_id: int | None = None
    status: str | None = None
    search: str | None = None


class ListDevicesHandler:
    def __init__(self, device_repository: DeviceRepository) -> None:
        self._devices = device_repository

    def handle(self, query: ListDevicesQuery) -> DevicePage:
        page = max(1, query.page)
        page_size = min(max(1, query.page_size), MAX_PAGE_SIZE)

        items, total = self._devices.list(
            branch_id=query.branch_id,
            status=query.status,
            search=query.search,
            offset=(page - 1) * page_size,
            limit=page_size,
        )
        total_all, active_all, unreachable_all = self._devices.summary()
        return DevicePage(
            items=[DeviceDTO.from_entity(device) for device in items],
            total=total,
            page=page,
            page_size=page_size,
            summary=DeviceSummaryDTO(
                total=total_all,
                active=active_all,
                unreachable=unreachable_all,
                inactive=max(0, total_all - active_all - unreachable_all),
            ),
        )


@dataclass(frozen=True, slots=True)
class GetDeviceQuery:
    device_id: int


@dataclass(frozen=True, slots=True)
class GetDeviceByPublicIdQuery:
    public_id: str


class GetDeviceHandler:
    """One device, including everything the last probe discovered."""

    def __init__(self, device_repository: DeviceRepository) -> None:
        self._devices = device_repository

    def handle(self, query: GetDeviceQuery) -> DeviceDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()
        return DeviceDTO.from_entity(device)


class GetDeviceByPublicIdHandler:
    """Resolve the URL-safe public id to the stored device."""

    def __init__(self, device_repository: DeviceRepository) -> None:
        self._devices = device_repository

    def handle(self, query: GetDeviceByPublicIdQuery) -> DeviceDTO:
        device = self._devices.get_by_public_id(query.public_id)
        if device is None:
            raise DeviceNotFound()
        return DeviceDTO.from_entity(device)
