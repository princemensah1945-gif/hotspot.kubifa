"""Persistence port for hotspot templates."""

from __future__ import annotations

from typing import Protocol

from app.templates.domain.entities.template import Template


class TemplateRepository(Protocol):
    def list(self) -> list[Template]:
        """Every template, defaults first then alphabetical by name."""
        ...

    def get(self, template_id: int) -> Template | None:
        ...

    def get_by_filename(self, filename: str) -> Template | None:
        ...

    def exists(self, *, name: str, filename: str, excluding_id: int | None = None) -> bool:
        """True when another row already uses `name` or `filename`."""
        ...

    def save(self, template: Template) -> Template:
        """Insert when `template.id` is None, otherwise update."""
        ...

    def delete(self, template_id: int) -> None:
        ...

    def count_defaults(self) -> int:
        """How many default templates exist (seeding guard)."""
        ...
