"""Reset a session: clear RADIUS credentials and disconnect the device."""

from __future__ import annotations

from dataclasses import dataclass

from app.sessions.application.dto import SessionActionDTO
from app.sessions.domain.services.session_service import SessionService


@dataclass(frozen=True, slots=True)
class ResetSessionCommand:
    mac: str
    device_id: int | None = None


class ResetSessionHandler:
    def __init__(self, service: SessionService) -> None:
        self._service = service

    def handle(self, command: ResetSessionCommand) -> SessionActionDTO:
        return SessionActionDTO.from_result(
            self._service.reset(command.mac, command.device_id)
        )
