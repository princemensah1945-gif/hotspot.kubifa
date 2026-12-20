"""Snooze an alert for a bounded number of minutes."""

from __future__ import annotations

from dataclasses import dataclass

from app.alerts.application.dto import AlertDTO
from app.alerts.domain.services.alert_service import AlertService


@dataclass(frozen=True, slots=True)
class SnoozeAlertCommand:
    alert_id: int
    duration_minutes: int


class SnoozeAlertHandler:
    def __init__(self, service: AlertService) -> None:
        self._service = service

    def handle(self, command: SnoozeAlertCommand) -> AlertDTO:
        return AlertDTO.from_entity(
            self._service.snooze(command.alert_id, command.duration_minutes)
        )
