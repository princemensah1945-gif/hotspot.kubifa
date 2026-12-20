"""Template list / local read / live read queries."""

from __future__ import annotations

from dataclasses import dataclass

from app.devices.application.dto import (
    LiveTemplateDTO,
    LocalTemplateDTO,
    TemplateCatalogDTO,
)
from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.services.template_service import TemplateService


@dataclass(frozen=True, slots=True)
class ListTemplatesQuery:
    device_id: int
    include_live: bool = False


class ListTemplatesHandler:
    """Files available locally, plus the router's own list when reachable."""

    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        template_service: TemplateService,
    ) -> None:
        self._devices = device_repository
        self._templates = template_service

    def handle(self, query: ListTemplatesQuery) -> TemplateCatalogDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        local = self._templates.list_files()
        live: list[str] | None = None
        live_error: str | None = None

        if query.include_live:
            # A router that refuses FTP must not break the file list.
            try:
                live = self._templates.live_files(device)
            except Exception as exc:  # noqa: BLE001 - reported, not raised
                live_error = str(exc)

        return TemplateCatalogDTO(local=local, live=live, live_error=live_error)


@dataclass(frozen=True, slots=True)
class GetLocalTemplateQuery:
    device_id: int
    filename: str


class GetLocalTemplateHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        template_service: TemplateService,
    ) -> None:
        self._devices = device_repository
        self._templates = template_service

    def handle(self, query: GetLocalTemplateQuery) -> LocalTemplateDTO:
        if self._devices.get(query.device_id) is None:
            raise DeviceNotFound()
        view = self._templates.local(query.filename)
        return LocalTemplateDTO(
            filename=view.template.filename,
            content=view.template.content,
            rendered=view.rendered,
            portal_base_url=view.portal_base_url,
            byte_size=view.template.byte_size,
            line_count=view.template.line_count,
            placeholder_count=view.template.portal_placeholder_count,
        )


@dataclass(frozen=True, slots=True)
class GetLiveTemplateQuery:
    device_id: int
    filename: str


class GetLiveTemplateHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        template_service: TemplateService,
    ) -> None:
        self._devices = device_repository
        self._templates = template_service

    def handle(self, query: GetLiveTemplateQuery) -> LiveTemplateDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()
        template = self._templates.live(device, query.filename)
        return LiveTemplateDTO(
            filename=template.filename,
            content=template.content,
            byte_size=template.byte_size,
            line_count=template.line_count,
            transfer_protocol=_transfer_protocol(),
        )


def _transfer_protocol() -> str:
    from app.core.config import get_settings

    return get_settings().file_transfer_protocol
