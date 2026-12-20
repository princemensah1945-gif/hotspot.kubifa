"""ApplyRadiusToDevice use case.

Pushes the configuration to each selected ACTIVE router with
`POST /rest/radius/add` (MikroTik REST API). Failures are reported per device.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from app.devices.domain.entities.device import RADIUS_REGISTERED
from app.devices.domain.entities.nas_client import NasClient
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.nas_repository import NasRepository
from app.radius.application.dto import RadiusApplyResultDTO, RadiusApplyTargetDTO
from app.radius.domain.exceptions import RadiusConfigNotFound
from app.radius.domain.repositories.radius_repository import RadiusRepository

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.radius.infrastructure.network.radius_applier import (
        MikroTikRadiusApplier,
        RadiusApplierFactory,
    )


@dataclass(frozen=True, slots=True)
class ApplyRadiusToDeviceCommand:
    config_id: int
    device_ids: list[int]


class ApplyRadiusToDeviceHandler:
    def __init__(
        self,
        *,
        repository: RadiusRepository,
        device_repository: DeviceRepository,
        nas_repository: NasRepository,
        applier_factory: "RadiusApplierFactory",
    ) -> None:
        self._configs = repository
        self._devices = device_repository
        self._nas = nas_repository
        self._applier_factory = applier_factory

    def handle(self, command: ApplyRadiusToDeviceCommand) -> RadiusApplyResultDTO:
        config = self._configs.get(command.config_id)
        if config is None:
            raise RadiusConfigNotFound()

        results = [
            self._apply_one(device_id, config)  # type: ignore[arg-type]
            for device_id in _unique(command.device_ids)
        ]
        return RadiusApplyResultDTO(
            config_id=command.config_id,
            name=config.name,
            server_ip=config.server_ip,
            applied=sum(1 for item in results if item.ok),
            results=results,
        )

    def _apply_one(self, device_id: int, config) -> RadiusApplyTargetDTO:  # noqa: ANN001
        device = self._devices.get(device_id)
        if device is None:
            return _failure(device_id, "", "Device not found.")
        if not device.is_active:
            return _failure(
                device_id,
                device.host_ip,
                f"Device is {device.status}; RADIUS is pushed to ACTIVE devices "
                "only.",
            )

        applier: "MikroTikRadiusApplier | None" = None
        try:
            applier = self._applier_factory(device)
            applier.open()
            applier.apply(config)
        except Exception as exc:  # noqa: BLE001 - reported per device
            return _failure(device_id, device.host_ip, _message(exc))
        finally:
            _close_quietly(applier)

        # Keep the router, the device row and the FreeRADIUS `nas` row on the
        # same secret. A config applied from the RADIUS page therefore becomes
        # the device's RADIUS secret from now on.
        if device.nas_secret != config.secret:
            device = device.change(nas_secret=config.secret)
        device.record_radius_status(RADIUS_REGISTERED)
        self._devices.update(device)
        self._nas.upsert(NasClient.for_device(device))

        return RadiusApplyTargetDTO(
            device_id=device_id, host_ip=device.host_ip, ok=True, error=None
        )


def _failure(device_id: int, host_ip: str, error: str) -> RadiusApplyTargetDTO:
    return RadiusApplyTargetDTO(
        device_id=device_id, host_ip=host_ip, ok=False, error=error
    )


def _unique(values: list[int]) -> list[int]:
    seen: list[int] = []
    for value in values:
        if value not in seen:
            seen.append(value)
    return seen


def _message(exc: Exception) -> str:
    text = getattr(exc, "message", None)
    return str(text or exc) or type(exc).__name__


def _close_quietly(applier: object | None) -> None:
    close: Callable[[], None] | None = getattr(applier, "close", None)  # type: ignore[assignment]
    if close is None:
        return
    try:
        close()
    except Exception:  # noqa: BLE001
        pass
