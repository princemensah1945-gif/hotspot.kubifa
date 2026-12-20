"""Template list + detail queries."""

from __future__ import annotations

from dataclasses import dataclass

from app.templates.application.dto import TemplateDTO
from app.templates.domain.exceptions import TemplateNotFound
from app.templates.domain.repositories.template_repository import TemplateRepository


class ListTemplatesHandler:
    def __init__(
        self, *, repository: TemplateRepository, portal_base_url: str
    ) -> None:
        self._repository = repository
        self._portal_base_url = portal_base_url

    def handle(self) -> list[TemplateDTO]:
        return [
            TemplateDTO.from_entity(template, self._portal_base_url)
            for template in self._repository.list()
        ]


@dataclass(frozen=True, slots=True)
class GetTemplateQuery:
    template_id: int


class GetTemplateHandler:
    def __init__(
        self, *, repository: TemplateRepository, portal_base_url: str
    ) -> None:
        self._repository = repository
        self._portal_base_url = portal_base_url

    def handle(self, query: GetTemplateQuery) -> TemplateDTO:
        template = self._repository.get(query.template_id)
        if template is None:
            raise TemplateNotFound()
        return TemplateDTO.from_entity(template, self._portal_base_url)
