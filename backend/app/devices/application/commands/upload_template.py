"""UploadTemplate use case - inject the portal URL and push to the router."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from app.alerts.domain.entities.alert import SOURCE_HTML_MISMATCH
from app.alerts.domain.services.alert_service import AlertService
from app.devices.application.dto import TemplateUploadDTO
from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.services.template_service import TemplateService

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class UploadTemplateCommand:
    device_id: int
    filename: str


class UploadTemplateHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        template_service: TemplateService,
        alert_service: AlertService | None = None,
        alerts: AlertService | None = None,
    ) -> None:
        self._devices = device_repository
        self._templates = template_service
        self._alerts = alert_service or alerts

    def handle(self, command: UploadTemplateCommand) -> TemplateUploadDTO:
        device = self._devices.get(command.device_id)
        if device is None:
            raise DeviceNotFound()

        outcome = self._templates.upload(device, command.filename)
        self._resolve_mismatch_alert(command.device_id, outcome.filename)
        return TemplateUploadDTO(
            filename=outcome.filename,
            bytes_written=outcome.bytes_written,
            portal_base_url=outcome.portal_base_url,
            placeholder_count=outcome.placeholder_count,
            uploaded_at=outcome.uploaded_at,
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
        except Exception:  # noqa: BLE001 - alert cleanup must not fail upload
            logger.warning(
                "Could not auto-resolve HTML mismatch alert for %s/%s",
                device_id,
                filename,
                exc_info=True,
            )
