"""Create an alert, deduplicating against open alerts of the same scope."""

from __future__ import annotations

from dataclasses import dataclass

from app.alerts.application.dto import AlertDTO
from app.alerts.domain.services.alert_service import AlertService


@dataclass(frozen=True, slots=True)
class CreateAlertCommand:
    severity: str
    source: str
    message: str
    device_id: int | None = None
    branch_id: int | None = None
    dedup_key: str | None = None


class CreateAlertHandler:
    def __init__(self, service: AlertService) -> None:
        self._service = service

    def handle(self, command: CreateAlertCommand) -> AlertDTO:
        alert, _created = self._service.create_or_dedup(
            severity=command.severity,
            source=command.source,
            message=command.message,
            device_id=command.device_id,
            branch_id=command.branch_id,
            dedup_key=command.dedup_key,
        )
        return AlertDTO.from_entity(alert)
