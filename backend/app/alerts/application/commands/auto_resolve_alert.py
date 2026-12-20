"""Auto-resolve alerts when a background task observes recovery."""

from __future__ import annotations

from dataclasses import dataclass

from app.alerts.domain.services.alert_service import AlertService


@dataclass(frozen=True, slots=True)
class AutoResolveAlertCommand:
    source: str
    device_id: int | None = None
    dedup_key: str | None = None


class AutoResolveAlertHandler:
    def __init__(self, service: AlertService) -> None:
        self._service = service

    def handle(self, command: AutoResolveAlertCommand) -> int:
        return self._service.auto_resolve(
            source=command.source,
            device_id=command.device_id,
            dedup_key=command.dedup_key,
        )
