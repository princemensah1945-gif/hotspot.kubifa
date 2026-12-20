"""`GET /sessions` handler: aggregate every ACTIVE router."""

from __future__ import annotations

from dataclasses import dataclass

from app.sessions.application.dto import LiveSessionsDTO
from app.sessions.domain.services.session_service import SessionService


@dataclass(frozen=True, slots=True)
class ListLiveSessionsQuery:
    """No filters yet; the dashboard shows the whole fleet."""


class ListLiveSessionsHandler:
    def __init__(self, service: SessionService) -> None:
        self._service = service

    def handle(
        self, query: ListLiveSessionsQuery | None = None
    ) -> LiveSessionsDTO:
        return LiveSessionsDTO.from_overview(self._service.list())
