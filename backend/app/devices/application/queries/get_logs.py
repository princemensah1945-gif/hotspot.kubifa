"""Router logs: the `/log` buffer, newest first.

The dashboard polls this while the Logs tab is open; the backend stays stateless
and returns at most `limit` entries so a long-running buffer cannot bloat the
response.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable

from app.devices.application.dto import LogEntryDTO, LogListDTO
from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.shared.clock import utcnow

if TYPE_CHECKING:  # typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory

MAX_LOG_LIMIT = 500

#: Topics that decide the badge colour in the UI. RouterOS writes
#: `topics=system,info` / `topics=system,error,critical`, so a substring match
#: is enough and avoids a fixed list that ages badly.
_SEVERITY_ORDER = ("critical", "error", "warning", "debug")


@dataclass(frozen=True, slots=True)
class GetLogsQuery:
    device_id: int
    limit: int = 200


class GetLogsHandler:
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

    def handle(self, query: GetLogsQuery) -> LogListDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            rows = adapter.list_logs()
        finally:
            try:
                adapter.close()
            except Exception:  # noqa: BLE001 - never mask the result
                pass

        limit = max(1, min(query.limit, MAX_LOG_LIMIT))
        entries = [_to_entry(row, index) for index, row in enumerate(rows)]
        # RouterOS appends; the UI wants the newest line on top.
        entries.reverse()

        return LogListDTO(
            device_id=device.id or query.device_id,
            host_ip=device.host_ip,
            fetched_at=self._clock(),
            total=len(entries),
            entries=entries[:limit],
        )


def _to_entry(row: dict[str, Any], index: int) -> LogEntryDTO:
    topics = str(row.get("topics") or "").strip()
    entry_id = str(row.get(".id") or "").strip() or f"log-{index}"
    return LogEntryDTO(
        id=entry_id,
        time=_text(row.get("time")),
        topic=topics or "system",
        message=str(row.get("message") or "").strip(),
        severity=_severity(topics),
    )


def _severity(topics: str) -> str:
    lowered = topics.lower()
    for level in _SEVERITY_ORDER:
        if level in lowered:
            return level
    return "info"


def _text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None
