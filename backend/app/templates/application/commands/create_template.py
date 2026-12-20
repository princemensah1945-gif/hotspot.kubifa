"""CreateTemplate use case."""

from __future__ import annotations

from dataclasses import dataclass

from app.templates.application.dto import TemplateDTO
from app.templates.domain.entities.template import Template
from app.templates.domain.exceptions import TemplateNameTaken
from app.templates.domain.repositories.template_repository import TemplateRepository


@dataclass(frozen=True, slots=True)
class CreateTemplateCommand:
    name: str
    filename: str
    content: str


class CreateTemplateHandler:
    def __init__(
        self, *, repository: TemplateRepository, portal_base_url: str
    ) -> None:
        self._repository = repository
        self._portal_base_url = portal_base_url

    def handle(self, command: CreateTemplateCommand) -> TemplateDTO:
        template = Template(
            name=command.name,
            filename=command.filename,
            content=command.content,
            is_default=False,
        )
        if self._repository.exists(
            name=template.name, filename=template.filename
        ):
            raise TemplateNameTaken()
        saved = self._repository.save(template)
        return TemplateDTO.from_entity(saved, self._portal_base_url)
