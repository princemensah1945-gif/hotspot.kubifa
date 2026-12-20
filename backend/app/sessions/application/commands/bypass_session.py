"""Bypass a device (`/ip/hotspot/ip-binding type=bypassed`)."""

from __future__ import annotations

from dataclasses import dataclass

from app.sessions.application.dto import SessionActionDTO
from app.sessions.domain.services.session_service import SessionService


@dataclass(frozen=True, slots=True)
class BypassSessionCommand:
    mac: str
    device_id: int | None = None


class BypassSessionHandler:
    def __init__(self, service: SessionService) -> None:
        self._service = service

    def handle(self, command: BypassSessionCommand) -> SessionActionDTO:
        return SessionActionDTO.from_result(
            self._service.bypass(command.mac, command.device_id)
        )
