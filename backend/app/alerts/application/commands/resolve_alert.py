"""Resolve an alert manually."""

from __future__ import annotations

from dataclasses import dataclass

from app.alerts.application.dto import AlertDTO
from app.alerts.domain.services.alert_service import AlertService


@dataclass(frozen=True, slots=True)
class ResolveAlertCommand:
    alert_id: int


class ResolveAlertHandler:
    def __init__(self, service: AlertService) -> None:
        self._service = service

    def handle(self, command: ResolveAlertCommand) -> AlertDTO:
        return AlertDTO.from_entity(self._service.resolve(command.alert_id))
