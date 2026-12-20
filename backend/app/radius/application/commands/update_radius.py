"""UpdateRadiusConfig use case."""

from __future__ import annotations

from dataclasses import dataclass

from app.radius.application.dto import RadiusConfigDTO
from app.radius.domain.exceptions import RadiusConfigNotFound, RadiusNameTaken
from app.radius.domain.repositories.radius_repository import RadiusRepository


@dataclass(frozen=True, slots=True)
class UpdateRadiusCommand:
    config_id: int
    name: str | None = None
    server_ip: str | None = None
    secret: str | None = None
    auth_port: int | None = None
    acct_port: int | None = None


class UpdateRadiusHandler:
    def __init__(self, *, repository: RadiusRepository) -> None:
        self._repository = repository

    def handle(self, command: UpdateRadiusCommand) -> RadiusConfigDTO:
        config = self._repository.get(command.config_id)
        if config is None:
            raise RadiusConfigNotFound()

        config.update(
            name=command.name,
            server_ip=command.server_ip,
            secret=command.secret,
            auth_port=command.auth_port,
            acct_port=command.acct_port,
        )
        if self._repository.exists(name=config.name, excluding_id=command.config_id):
            raise RadiusNameTaken()
        return RadiusConfigDTO.from_entity(self._repository.save(config))
