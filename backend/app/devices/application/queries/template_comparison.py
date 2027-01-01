"""Local vs Live hotspot file comparison.

The local side comes from the templates catalogue (database, seeded from
`app/templates/hotspot/public/`). For every file:

  1. inject `PORTAL_BASE_URL` into the local copy;
  2. download the live copy over FTP/SFTP;
  3. hash both (SHA-256 + MD5);
  4. classify the pair as MATCH, MISMATCH or MISSING.

The handler receives a `local_provider` callable rather than the templates
repository itself, so the Devices context stays decoupled from the Templates
context's persistence.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.alerts.domain.entities.alert import SOURCE_HTML_MISMATCH
from app.devices.domain.exceptions import (
    DeviceNotFound,
    FileTransferError,
    TemplateNotFound,
)
from app.devices.domain.repositories.device_repository import DeviceRepository

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.branches.domain.repositories.branch_repository import BranchRepository
    from app.devices.infrastructure.network.file_transfer import (
        FileTransferFactory,
        FileTransferPort,
    )

MATCH = "MATCH"
MISMATCH = "MISMATCH"
MISSING = "MISSING"

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class LocalTemplateSnapshot:
    """A local template the comparison can use (DB row or shipped file)."""

    template_id: int | None
    name: str
    filename: str
    content: str


@dataclass(frozen=True, slots=True)
class TemplateComparisonDTO:
    filename: str
    name: str
    template_id: int | None
    status: str
    #: Raw local content (still contains `{{PORTAL_BASE_URL}}`).
    local_content: str
    #: Local content with PORTAL_BASE_URL injected - what a push would send.
    local_rendered: str
    local_hash: str
    local_md5: str
    live_content: str | None
    live_hash: str | None
    live_md5: str | None
    #: Set when the file could not be read (missing or transport failure).
    live_error: str | None
    local_bytes: int
    live_bytes: int | None


@dataclass(frozen=True, slots=True)
class CompareHotspotFilesQuery:
    device_id: int


@dataclass(frozen=True, slots=True)
class CompareHotspotFileQuery:
    device_id: int
    filename: str


class CompareHotspotFilesHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        local_provider: Callable[[], list[LocalTemplateSnapshot]],
        transfer_factory: "FileTransferFactory",
        portal_base_url: str,
        branch_repository: "BranchRepository | None" = None,
        branches: "BranchRepository | None" = None,
        alert_service: Any | None = None,
        alerts: Any | None = None,
    ) -> None:
        self._devices = device_repository
        self._local_provider = local_provider
        self._transfer_factory = transfer_factory
        self._portal_base_url = portal_base_url
        self._branches = branch_repository or branches
        self._alerts = alert_service or alerts

    # ----------------------------------------------------------------- list --
    def handle(self, query: CompareHotspotFilesQuery) -> list[TemplateComparisonDTO]:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        local = self._local_provider()
        transfer: "FileTransferPort | None" = None
        open_error: str | None = None
        try:
            transfer = self._transfer_factory(device)
            transfer.open()
        except Exception as exc:  # noqa: BLE001 - reported per file
            open_error = _message(exc)
            transfer = None

        branch = (
            self._branches.get(int(device.branch_id))
            if self._branches is not None and device.branch_id is not None
            else None
        )
        try:
            results = [
                _compare_one(
                    item,
                    transfer,
                    open_error,
                    self._portal_base_url,
                    device.branch_id,
                    branch_slug=branch.branch_slug if branch is not None else None,
                    portal_key=branch.portal_key if branch is not None else None,
                )
                for item in local
            ]
        finally:
            _close_quietly(transfer)
        self._resolve_matches(device.id, results)
        return results

    # ---------------------------------------------------------------- one ----
    def handle_one(self, query: CompareHotspotFileQuery) -> TemplateComparisonDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        item = next(
            (
                candidate
                for candidate in self._local_provider()
                if candidate.filename == query.filename
            ),
            None,
        )
        if item is None:
            raise TemplateNotFound(
                f"{query.filename} is not in the template catalogue."
            )

        transfer: "FileTransferPort | None" = None
        open_error: str | None = None
        try:
            transfer = self._transfer_factory(device)
            transfer.open()
        except Exception as exc:  # noqa: BLE001 - reported, not raised
            open_error = _message(exc)
            transfer = None

        branch = (
            self._branches.get(int(device.branch_id))
            if self._branches is not None and device.branch_id is not None
            else None
        )
        try:
            result = _compare_one(
                item,
                transfer,
                open_error,
                self._portal_base_url,
                device.branch_id,
                branch_slug=branch.branch_slug if branch is not None else None,
                portal_key=branch.portal_key if branch is not None else None,
            )
        finally:
            _close_quietly(transfer)
        self._resolve_matches(device.id, [result])
        return result

    def _resolve_matches(
        self, device_id: int | None, results: list[TemplateComparisonDTO]
    ) -> None:
        if self._alerts is None or device_id is None:
            return
        for item in results:
            if item.status != MATCH:
                continue
            try:
                self._alerts.auto_resolve(
                    source=SOURCE_HTML_MISMATCH,
                    device_id=device_id,
                    dedup_key=f"html-mismatch:{device_id}:{item.filename}",
                )
            except Exception:  # noqa: BLE001 - alert cleanup is best effort
                logger.warning(
                    "Could not auto-resolve HTML mismatch alert for %s/%s",
                    device_id,
                    item.filename,
                    exc_info=True,
                )


def _compare_one(
    item: LocalTemplateSnapshot,
    transfer: "FileTransferPort | None",
    open_error: str | None,
    portal_base_url: str,
    branch_id: int | None = None,
    *,
    branch_slug: str | None = None,
    portal_key: str | None = None,
) -> TemplateComparisonDTO:
    rendered = render_local(
        item.content,
        portal_base_url,
        branch_id,
        branch_slug=branch_slug,
        portal_key=portal_key,
    )
    local_hash = _sha256(rendered)
    local_md5 = _md5(rendered)

    live_content: str | None = None
    live_error: str | None = open_error

    if transfer is not None and open_error is None:
        try:
            live_content = transfer.read_template(item.filename)
            live_error = None
        except TemplateNotFound:
            live_content = None
            live_error = f"{item.filename} is not present on the router."
        except FileTransferError as exc:
            live_content = None
            live_error = _message(exc)

    if live_content is None:
        return TemplateComparisonDTO(
            filename=item.filename,
            name=item.name,
            template_id=item.template_id,
            status=MISSING,
            local_content=item.content,
            local_rendered=rendered,
            local_hash=local_hash,
            local_md5=local_md5,
            live_content=None,
            live_hash=None,
            live_md5=None,
            live_error=live_error,
            local_bytes=len(rendered.encode("utf-8")),
            live_bytes=None,
        )

    live_hash = _sha256(live_content)
    return TemplateComparisonDTO(
        filename=item.filename,
        name=item.name,
        template_id=item.template_id,
        status=MATCH if live_hash == local_hash else MISMATCH,
        local_content=item.content,
        local_rendered=rendered,
        local_hash=local_hash,
        local_md5=local_md5,
        live_content=live_content,
        live_hash=live_hash,
        live_md5=_md5(live_content),
        live_error=None,
        local_bytes=len(rendered.encode("utf-8")),
        live_bytes=len(live_content.encode("utf-8")),
    )


def render_local(
    content: str,
    portal_base_url: str,
    branch_id: int | None = None,
    *,
    branch_slug: str | None = None,
    portal_key: str | None = None,
) -> str:
    """Substitute every portal placeholder exactly as an upload would.

    Mirrors `Template.render`: the portal identity becomes the device's branch
    so the local hash equals the bytes pushed to that router. Without a branch
    the branch path segment is dropped, matching the catalogue preview.
    """
    from app.shared.template_security import render_template_content

    return render_template_content(
        content,
        portal_base_url,
        branch_id,
        branch_slug=branch_slug,
        portal_key=portal_key,
        allow_local_http=True,
    )


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _md5(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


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
