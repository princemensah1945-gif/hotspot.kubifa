"""UploadTemplate use case - inject the portal URL and push to the router."""

from __future__ import annotations

from dataclasses import dataclass

from app.devices.application.dto import TemplateUploadDTO
from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.services.template_service import TemplateService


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
    ) -> None:
        self._devices = device_repository
        self._templates = template_service

    def handle(self, command: UploadTemplateCommand) -> TemplateUploadDTO:
        device = self._devices.get(command.device_id)
        if device is None:
            raise DeviceNotFound()

        outcome = self._templates.upload(device, command.filename)
        return TemplateUploadDTO(
            filename=outcome.filename,
            bytes_written=outcome.bytes_written,
            portal_base_url=outcome.portal_base_url,
            placeholder_count=outcome.placeholder_count,
            uploaded_at=outcome.uploaded_at,
        )
