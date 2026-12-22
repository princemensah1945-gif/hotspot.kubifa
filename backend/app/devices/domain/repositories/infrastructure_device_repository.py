"""Repository port for downstream infrastructure devices."""

from __future__ import annotations

from typing import Protocol

from app.devices.domain.entities.infrastructure_device import InfrastructureDevice


class InfrastructureDeviceRepository(Protocol):
    def add(self, device: InfrastructureDevice) -> InfrastructureDevice: ...

    def update(self, device: InfrastructureDevice) -> InfrastructureDevice: ...

    def delete(self, device_id: int) -> None: ...

    def get(self, device_id: int) -> InfrastructureDevice | None: ...

    def find_by_static_ip(
        self, branch_id: int, static_ip: str
    ) -> InfrastructureDevice | None: ...

    def list(self, *, branch_id: int | None = None) -> list[InfrastructureDevice]: ...
