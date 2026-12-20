"""Device repository port."""

from __future__ import annotations

from typing import Protocol

from app.devices.domain.entities.device import Device


class DeviceRepository(Protocol):
    def add(self, device: Device) -> Device:
        """Persist a new device; raises `DeviceHostAlreadyRegistered`."""
        ...

    def update(self, device: Device) -> Device:
        """Persist changes; raises `DeviceNotFound`."""
        ...

    def delete(self, device_id: int) -> None:
        """Remove a device; raises `DeviceNotFound`."""
        ...

    def get(self, device_id: int) -> Device | None: ...

    def get_by_public_id(self, public_id: str) -> Device | None: ...

    def get_by_host(self, host_ip: str) -> Device | None: ...

    def list(
        self,
        *,
        branch_id: int | None,
        status: str | None,
        search: str | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Device], int]:
        """Return ``(items, total)`` for the requested page."""
        ...

    def summary(self) -> tuple[int, int, int]:
        """Return ``(total, active, unreachable)`` across every device."""
        ...
