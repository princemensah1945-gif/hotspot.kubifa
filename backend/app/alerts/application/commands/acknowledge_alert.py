"""Acknowledge an alert."""

from __future__ import annotations

from dataclasses import dataclass

from app.alerts.application.dto import AlertDTO
from app.alerts.domain.services.alert_service import AlertService


@dataclass(frozen=True, slots=True)
class AcknowledgeAlertCommand:
    alert_id: int


class AcknowledgeAlertHandler:
    def __init__(self, service: AlertService) -> None:
        self._service = service

    def handle(self, command: AcknowledgeAlertCommand) -> AlertDTO:
        return AlertDTO.from_entity(self._service.acknowledge(command.alert_id))
