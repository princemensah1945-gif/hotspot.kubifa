"""CreateRadius use case (custom, non-default configuration)."""

from __future__ import annotations

from dataclasses import dataclass

from app.radius.application.dto import RadiusConfigDTO
from app.radius.domain.entities.radius_config import RadiusConfig
from app.radius.domain.exceptions import RadiusNameTaken
from app.radius.domain.repositories.radius_repository import RadiusRepository


@dataclass(frozen=True, slots=True)
class CreateRadiusCommand:
    name: str
    server_ip: str
    secret: str
    auth_port: int = 1812
    acct_port: int = 1813


class CreateRadiusHandler:
    def __init__(self, *, repository: RadiusRepository) -> None:
        self._repository = repository

    def handle(self, command: CreateRadiusCommand) -> RadiusConfigDTO:
        config = RadiusConfig(
            name=command.name,
            server_ip=command.server_ip,
            secret=command.secret,
            auth_port=command.auth_port,
            acct_port=command.acct_port,
            is_default=False,
        )
        if self._repository.exists(name=config.name):
            raise RadiusNameTaken()
        return RadiusConfigDTO.from_entity(self._repository.save(config))
