"""Kick out a live hotspot session (`/ip/hotspot/active/remove`)."""

from __future__ import annotations

from dataclasses import dataclass

from app.sessions.application.dto import SessionActionDTO
from app.sessions.domain.services.session_service import SessionService


@dataclass(frozen=True, slots=True)
class KickSessionCommand:
    mac: str
    device_id: int | None = None


class KickSessionHandler:
    def __init__(self, service: SessionService) -> None:
        self._service = service

    def handle(self, command: KickSessionCommand) -> SessionActionDTO:
        return SessionActionDTO.from_result(
            self._service.kick(command.mac, command.device_id)
        )
