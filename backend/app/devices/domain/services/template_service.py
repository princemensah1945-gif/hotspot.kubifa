"""Hotspot template service - local read, live read, injected upload.

The rules that matter:

* the **local** file is the source of truth and keeps `{{PORTAL_BASE_URL}}`;
* `PORTAL_BASE_URL` is substituted only on the way out to the router, so the
  same template can be shipped to a staging and a production portal;
* reading the live file and writing it are separate operations - the UI needs to
  download first, compare, and only then upload.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Callable

from app.devices.domain.entities.device import Device
from app.devices.domain.entities.hotspot_template import HotspotTemplate
from app.devices.domain.repositories.template_repository import TemplateRepository
from app.shared.clock import utcnow

if TYPE_CHECKING:  # typing only - the domain must not import infrastructure
    from app.branches.domain.repositories.branch_repository import BranchRepository
    from app.devices.infrastructure.network.file_transfer import FileTransferFactory


@dataclass(frozen=True, slots=True)
class LocalTemplateView:
    """The local file plus what it becomes once the portal URL is injected."""

    template: HotspotTemplate
    rendered: str
    portal_base_url: str


@dataclass(frozen=True, slots=True)
class TemplateUpload:
    filename: str
    bytes_written: int
    portal_base_url: str
    placeholder_count: int
    uploaded_at: datetime


class TemplateService:
    def __init__(
        self,
        *,
        repository: TemplateRepository,
        transfer_factory: "FileTransferFactory",
        portal_base_url: str,
        clock: Callable[[], datetime] = utcnow,
        branch_repository: "BranchRepository | None" = None,
        branches: "BranchRepository | None" = None,
        branch_repo: "BranchRepository | None" = None,
    ) -> None:
        self._repository = repository
        self._transfer_factory = transfer_factory
        self._portal_base_url = portal_base_url
        self._clock = clock
        self._branches = branch_repository or branches or branch_repo

    # ----------------------------------------------------------------- local --
    def list_files(self) -> list[str]:
        return self._repository.list()

    def local(self, filename: str) -> LocalTemplateView:
        template = self._repository.read(filename)
        return LocalTemplateView(
            template=template,
            rendered=template.render(self._portal_base_url),
            portal_base_url=self._portal_base_url,
        )

    # ------------------------------------------------------------------ live --
    def live(self, device: Device, filename: str) -> HotspotTemplate:
        transfer = self._transfer_factory(device)
        try:
            transfer.open()
            content = transfer.read_template(filename)
        finally:
            _close_quietly(transfer)
        return HotspotTemplate(filename=filename, content=content, source="live")

    def live_files(self, device: Device) -> list[str]:
        transfer = self._transfer_factory(device)
        try:
            transfer.open()
            return transfer.list_templates()
        finally:
            _close_quietly(transfer)

    # ---------------------------------------------------------------- upload --
    def upload(self, device: Device, filename: str) -> TemplateUpload:
        view = self.local(filename)
        if not view.template.has_portal_placeholder:
            # Not fatal - RouterOS may serve a page that never links back - but
            # the response reports it so the UI can warn.
            pass

        # The device's branch resolves to `/<branch_slug>/<portal_key>` so
        # the router links hotspot clients to the right public portal.
        branch = (
            self._branches.get(int(device.branch_id))
            if self._branches is not None and device.branch_id is not None
            else None
        )
        branch_slug = (
            getattr(branch, "branch_slug", None)
            if branch is not None
            else getattr(device, "branch_slug", None)
        )
        portal_key = (
            getattr(branch, "portal_key", None)
            if branch is not None
            else getattr(device, "portal_key", None)
        )
        rendered = view.template.render(
            self._portal_base_url,
            device.branch_id,
            branch_slug=branch_slug,
            portal_key=portal_key,
        )

        transfer = self._transfer_factory(device)
        try:
            transfer.open()
            written = transfer.write_template(filename, rendered)
        finally:
            _close_quietly(transfer)

        return TemplateUpload(
            filename=filename,
            bytes_written=written,
            portal_base_url=self._portal_base_url,
            placeholder_count=view.template.portal_placeholder_count,
            uploaded_at=self._clock(),
        )


def _close_quietly(transfer: object) -> None:
    close = getattr(transfer, "close", None)
    if close is None:
        return
    try:
        close()
    except Exception:  # noqa: BLE001 - closing must never mask the real result
        pass
