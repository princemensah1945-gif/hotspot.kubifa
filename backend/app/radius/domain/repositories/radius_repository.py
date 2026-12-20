"""Persistence port for RADIUS configurations."""

from __future__ import annotations

from typing import Protocol

from app.radius.domain.entities.radius_config import RadiusConfig


class RadiusRepository(Protocol):
    def list(self) -> list[RadiusConfig]:
        """Defaults first, then alphabetical."""
        ...

    def get(self, config_id: int) -> RadiusConfig | None:
        ...

    def get_by_name(self, name: str) -> RadiusConfig | None:
        ...

    def exists(self, *, name: str, excluding_id: int | None = None) -> bool:
        ...

    def save(self, config: RadiusConfig) -> RadiusConfig:
        ...

    def delete(self, config_id: int) -> None:
        ...
