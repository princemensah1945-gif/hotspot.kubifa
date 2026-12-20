"""UpdateTemplate use case (edit name and/or content of any template)."""

from __future__ import annotations

from dataclasses import dataclass

from app.templates.application.dto import TemplateDTO
from app.templates.domain.exceptions import TemplateNameTaken, TemplateNotFound
from app.templates.domain.repositories.template_repository import TemplateRepository


@dataclass(frozen=True, slots=True)
class UpdateTemplateCommand:
    template_id: int
    name: str | None = None
    content: str | None = None


class UpdateTemplateHandler:
    def __init__(
        self, *, repository: TemplateRepository, portal_base_url: str
    ) -> None:
        self._repository = repository
        self._portal_base_url = portal_base_url

    def handle(self, command: UpdateTemplateCommand) -> TemplateDTO:
        template = self._repository.get(command.template_id)
        if template is None:
            raise TemplateNotFound()

        if command.name is not None:
            template.rename(command.name)
        if command.content is not None:
            template.replace_content(command.content)

        if self._repository.exists(
            name=template.name,
            filename=template.filename,
            excluding_id=command.template_id,
        ):
            raise TemplateNameTaken()

        saved = self._repository.save(template)
        return TemplateDTO.from_entity(saved, self._portal_base_url)
