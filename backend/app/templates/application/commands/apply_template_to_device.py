"""ApplyTemplateToDevice use case.

Injects the portal placeholders into the stored template and pushes it to one
or more ACTIVE routers over FTP/SFTP. Rendering happens PER DEVICE because
`{{BRANCH_ID}}` resolves to the device's own branch, so one shared template
links every router to its own branch catalogue. Each device is handled
independently so one unreachable router does not hide the result for the others.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

from app.alerts.domain.entities.alert import SOURCE_HTML_MISMATCH
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.templates.application.dto import (
    TemplateApplyResultDTO,
    TemplateApplyTargetDTO,
)
from app.templates.domain.exceptions import TemplateNotFound
from app.templates.domain.repositories.template_repository import TemplateRepository

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.branches.domain.repositories.branch_repository import BranchRepository
    from app.devices.domain.entities.device import Device
    from app.devices.infrastructure.network.file_transfer import (
        FileTransferFactory,
        FileTransferPort,
    )

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ApplyTemplateToDeviceCommand:
    template_id: int
    device_ids: list[int]


class ApplyTemplateToDeviceHandler:
    def __init__(
        self,
        *,
        template_repository: TemplateRepository,
        device_repository: DeviceRepository,
        transfer_factory: "FileTransferFactory",
        portal_base_url: str,
        branch_repository: "BranchRepository | None" = None,
        branches: "BranchRepository | None" = None,
        alert_service: Any | None = None,
        alerts: Any | None = None,
    ) -> None:
        self._templates = template_repository
        self._devices = device_repository
        self._transfer_factory = transfer_factory
        self._portal_base_url = portal_base_url
        self._branches = branch_repository or branches
        self._alerts = alert_service or alerts

    def handle(self, command: ApplyTemplateToDeviceCommand) -> TemplateApplyResultDTO:
        template = self._templates.get(command.template_id)
        if template is None:
            raise TemplateNotFound()

        results: list[TemplateApplyTargetDTO] = []
        for device_id in _unique(command.device_ids):
            device = self._devices.get(device_id)
            if device is None:
                results.append(_failure(device_id, "", "Device not found."))
                continue
            if not device.is_active:
                results.append(
                    _failure(
                        device_id,
                        device.host_ip,
                        f"Device is {device.status}; templates are pushed to "
                        "ACTIVE devices only.",
                    )
                )
                continue

            # Rendered PER DEVICE: the device's branch supplies
            # `/<branch_slug>/<portal_key>`, so one shared template serves
            # every branch correctly.
            branch = (
                self._branches.get(int(device.branch_id))
                if self._branches is not None and device.branch_id is not None
                else None
            )
            rendered = template.render(
                self._portal_base_url,
                device.branch_id,
                branch_slug=branch.branch_slug if branch is not None else None,
                portal_key=branch.portal_key if branch is not None else None,
            )
            outcome = self._apply_one(
                device_id, device, template.filename, rendered
            )
            results.append(outcome)
            if outcome.ok:
                self._resolve_mismatch_alert(device_id, template.filename)

        return TemplateApplyResultDTO(
            template_id=command.template_id,
            filename=template.filename,
            portal_base_url=self._portal_base_url,
            applied=sum(1 for item in results if item.ok),
            results=results,
        )

    def _apply_one(
        self, device_id: int, device: "Device", filename: str, rendered: str
    ) -> TemplateApplyTargetDTO:
        transfer: "FileTransferPort | None" = None
        try:
            transfer = self._transfer_factory(device)
            transfer.open()
            written = transfer.write_template(filename, rendered)
        except Exception as exc:  # noqa: BLE001 - reported per device
            return _failure(device_id, device.host_ip, _message(exc))
        finally:
            _close_quietly(transfer)

        return TemplateApplyTargetDTO(
            device_id=device_id,
            host_ip=device.host_ip,
            ok=True,
            bytes_written=written,
            error=None,
        )

    def _resolve_mismatch_alert(self, device_id: int, filename: str) -> None:
        if self._alerts is None:
            return
        try:
            self._alerts.auto_resolve(
                source=SOURCE_HTML_MISMATCH,
                device_id=device_id,
                dedup_key=f"html-mismatch:{device_id}:{filename}",
            )
        except Exception:  # noqa: BLE001 - alert cleanup must not fail push
            logger.warning(
                "Could not auto-resolve HTML mismatch alert for %s/%s",
                device_id,
                filename,
                exc_info=True,
            )


def _failure(device_id: int, host_ip: str, error: str) -> TemplateApplyTargetDTO:
    return TemplateApplyTargetDTO(
        device_id=device_id,
        host_ip=host_ip,
        ok=False,
        bytes_written=0,
        error=error,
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


def _close_quietly(transfer: object | None) -> None:
    close: Callable[[], None] | None = getattr(transfer, "close", None)  # type: ignore[assignment]
    if close is None:
        return
    try:
        close()
    except Exception:  # noqa: BLE001 - closing must never mask the result
        pass
