"""Router backups: list, create, download, delete.

A backup lives in the router's `/file` menu - nothing is copied to this server.
Download therefore streams the file over FTP/SFTP on demand, and creation uses
`/system/backup/save` (binary backup, restorable from the Files menu).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable

from app.devices.application.dto import BackupFileDTO, BackupListDTO
from app.devices.domain.exceptions import (
    DeviceNotFound,
    FileTransferError,
    InvalidDevice,
    TemplateNotFound,
)
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.shared.clock import utcnow

if TYPE_CHECKING:  # typing only
    from app.devices.infrastructure.network.file_transfer import FileTransferFactory
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory

#: RouterOS accepts a plain name and appends `.backup` itself.
_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}$")


@dataclass(frozen=True, slots=True)
class ListBackupsQuery:
    device_id: int


class ListBackupsHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        adapter_factory: "AdapterFactory",
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._devices = device_repository
        self._adapter_factory = adapter_factory
        self._clock = clock

    def handle(self, query: ListBackupsQuery) -> BackupListDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            files = adapter.list_files()
        finally:
            _close_quietly(adapter)

        return _backup_list(
            device.id or query.device_id, device.host_ip, files, self._clock
        )


@dataclass(frozen=True, slots=True)
class CreateBackupCommand:
    device_id: int
    #: Optional base name; RouterOS appends `.backup`. Defaults to a timestamp.
    name: str | None = None


class CreateBackupHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        adapter_factory: "AdapterFactory",
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._devices = device_repository
        self._adapter_factory = adapter_factory
        self._clock = clock

    def handle(self, command: CreateBackupCommand) -> BackupListDTO:
        device = self._devices.get(command.device_id)
        if device is None:
            raise DeviceNotFound()

        name = (command.name or "").strip()
        if name.lower().endswith(".backup"):
            name = name[: -len(".backup")]
        if not name:
            name = f"hotspot.kubifa-{device.host_ip.replace('.', '-')}-{self._clock():%Y%m%d-%H%M%S}"
        if not _NAME_PATTERN.match(name):
            raise InvalidDevice(
                "Backup name may only contain letters, digits, dot, dash and "
                "underscore (max 60 characters)."
            )

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            adapter.create_backup(name)
            files = adapter.list_files()
        finally:
            _close_quietly(adapter)

        return _backup_list(
            device.id or command.device_id, device.host_ip, files, self._clock
        )


@dataclass(frozen=True, slots=True)
class DeleteBackupCommand:
    device_id: int
    file_id: str


class DeleteBackupHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        adapter_factory: "AdapterFactory",
    ) -> None:
        self._devices = device_repository
        self._adapter_factory = adapter_factory

    def handle(self, command: DeleteBackupCommand) -> None:
        file_id = (command.file_id or "").strip()
        if not file_id:
            raise InvalidDevice("A backup file id is required.")

        device = self._devices.get(command.device_id)
        if device is None:
            raise DeviceNotFound()

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            adapter.remove_file(file_id)
        finally:
            _close_quietly(adapter)


@dataclass(frozen=True, slots=True)
class DownloadBackupQuery:
    device_id: int
    filename: str


@dataclass(frozen=True, slots=True)
class BackupDownload:
    filename: str
    content: bytes


class DownloadBackupHandler:
    """Streams a backup over FTP/SFTP; the file must exist on the router."""

    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        adapter_factory: "AdapterFactory",
        transfer_factory: "FileTransferFactory",
    ) -> None:
        self._devices = device_repository
        self._adapter_factory = adapter_factory
        self._transfer_factory = transfer_factory

    def handle(self, query: DownloadBackupQuery) -> BackupDownload:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        requested = (query.filename or "").strip()
        if not requested:
            raise InvalidDevice("A backup file name is required.")

        # Only files the router itself reports as backups may be downloaded:
        # this blocks traversal and arbitrary file reads.
        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            files = adapter.list_files()
        finally:
            _close_quietly(adapter)

        known = {
            str(row.get("name") or "")
            for row in files
            if str(row.get("type") or "").lower() == "backup"
            or str(row.get("name") or "").lower().endswith(".backup")
        }
        if requested not in known:
            raise TemplateNotFound(f"{requested} is not a backup on this router.")

        transfer = self._transfer_factory(device)
        try:
            transfer.open()
            content = transfer.download_file(requested)
        finally:
            _close_quietly(transfer)

        if not content:
            raise FileTransferError("The router returned an empty backup file.")
        return BackupDownload(filename=requested, content=content)


def _backup_list(
    device_id: int,
    host_ip: str,
    files: list[dict[str, Any]],
    clock: Callable[[], datetime],
) -> BackupListDTO:
    return BackupListDTO(
        device_id=device_id,
        host_ip=host_ip,
        fetched_at=clock(),
        files=[
            _to_backup(row)
            for row in files
            if str(row.get("type") or "").lower() == "backup"
            or str(row.get("name") or "").lower().endswith(".backup")
        ],
    )


def _to_backup(row: dict[str, Any]) -> BackupFileDTO:
    return BackupFileDTO(
        id=_text(row.get(".id")),
        name=str(row.get("name") or ""),
        size=_int(row.get("size")),
        created=_text(row.get("creation-time")) or _text(row.get("last-modified")),
        type=str(row.get("type") or "backup"),
    )


def _text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _close_quietly(adapter: object) -> None:
    close = getattr(adapter, "close", None)
    if close is None:
        return
    try:
        close()
    except Exception:  # noqa: BLE001 - closing must never mask the result
        pass
