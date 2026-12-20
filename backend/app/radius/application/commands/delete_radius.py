"""DeleteRadiusConfig use case.

The default configuration is protected: the API returns 403.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.radius.domain.exceptions import RadiusConfigNotFound, RadiusConfigProtected
from app.radius.domain.repositories.radius_repository import RadiusRepository


@dataclass(frozen=True, slots=True)
class DeleteRadiusCommand:
    config_id: int


class DeleteRadiusHandler:
    def __init__(self, *, repository: RadiusRepository) -> None:
        self._repository = repository

    def handle(self, command: DeleteRadiusCommand) -> None:
        config = self._repository.get(command.config_id)
        if config is None:
            raise RadiusConfigNotFound()
        if config.is_default:
            raise RadiusConfigProtected()
        self._repository.delete(command.config_id)
