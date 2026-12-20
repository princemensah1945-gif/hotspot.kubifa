"""Ban a device (`/ip/hotspot/ip-binding type=blocked`)."""

from __future__ import annotations

from dataclasses import dataclass

from app.sessions.application.dto import SessionActionDTO
from app.sessions.domain.services.session_service import SessionService


@dataclass(frozen=True, slots=True)
class BanSessionCommand:
    mac: str
    device_id: int | None = None


class BanSessionHandler:
    def __init__(self, service: SessionService) -> None:
        self._service = service

    def handle(self, command: BanSessionCommand) -> SessionActionDTO:
        return SessionActionDTO.from_result(
            self._service.ban(command.mac, command.device_id)
        )
