"""RADIUS configuration list + detail queries."""

from __future__ import annotations

from dataclasses import dataclass

from app.radius.application.dto import RadiusConfigDTO
from app.radius.domain.exceptions import RadiusConfigNotFound
from app.radius.domain.repositories.radius_repository import RadiusRepository


class ListRadiusHandler:
    def __init__(self, *, repository: RadiusRepository) -> None:
        self._repository = repository

    def handle(self) -> list[RadiusConfigDTO]:
        return [
            RadiusConfigDTO.from_entity(config)
            for config in self._repository.list()
        ]


@dataclass(frozen=True, slots=True)
class GetRadiusQuery:
    config_id: int


class GetRadiusHandler:
    def __init__(self, *, repository: RadiusRepository) -> None:
        self._repository = repository

    def handle(self, query: GetRadiusQuery) -> RadiusConfigDTO:
        config = self._repository.get(query.config_id)
        if config is None:
            raise RadiusConfigNotFound()
        return RadiusConfigDTO.from_entity(config)
