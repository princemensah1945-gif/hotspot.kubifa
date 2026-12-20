"""DeleteTemplate use case.

Default templates are protected: the API returns 403 instead of deleting them.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.templates.domain.exceptions import TemplateNotFound, TemplateProtected
from app.templates.domain.repositories.template_repository import TemplateRepository


@dataclass(frozen=True, slots=True)
class DeleteTemplateCommand:
    template_id: int


class DeleteTemplateHandler:
    def __init__(self, *, repository: TemplateRepository) -> None:
        self._repository = repository

    def handle(self, command: DeleteTemplateCommand) -> None:
        template = self._repository.get(command.template_id)
        if template is None:
            raise TemplateNotFound()
        if template.is_default:
            raise TemplateProtected()
        self._repository.delete(command.template_id)
