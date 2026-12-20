"""SQLAlchemy adapter for the template repository port."""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.templates.domain.entities.template import Template
from app.templates.domain.exceptions import TemplateNotFound
from app.templates.infrastructure.persistence.sqlalchemy.models import TemplateModel


class SqlAlchemyTemplateRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # -------------------------------------------------------------- queries --
    def list(self) -> list[Template]:
        rows = self._session.execute(
            select(TemplateModel).order_by(
                TemplateModel.is_default.desc(), TemplateModel.name.asc()
            )
        ).scalars()
        return [_to_entity(row) for row in rows]

    def get(self, template_id: int) -> Template | None:
        row = self._session.get(TemplateModel, template_id)
        return None if row is None else _to_entity(row)

    def get_by_filename(self, filename: str) -> Template | None:
        row = self._session.execute(
            select(TemplateModel).where(TemplateModel.filename == filename)
        ).scalar_one_or_none()
        return None if row is None else _to_entity(row)

    def exists(
        self, *, name: str, filename: str, excluding_id: int | None = None
    ) -> bool:
        statement = select(func.count()).select_from(TemplateModel).where(
            or_(TemplateModel.name == name, TemplateModel.filename == filename)
        )
        if excluding_id is not None:
            statement = statement.where(TemplateModel.id != excluding_id)
        return bool(self._session.execute(statement).scalar_one())

    def count_defaults(self) -> int:
        statement = (
            select(func.count())
            .select_from(TemplateModel)
            .where(TemplateModel.is_default.is_(True))
        )
        return int(self._session.execute(statement).scalar_one())

    # -------------------------------------------------------------- writes ---
    def save(self, template: Template) -> Template:
        if template.id is None:
            row = TemplateModel(
                name=template.name,
                filename=template.filename,
                content=template.content,
                content_hash=template.hash,
                is_default=template.is_default,
            )
            self._session.add(row)
            self._session.flush()
            return _to_entity(row)

        row = self._session.get(TemplateModel, template.id)
        if row is None:
            raise TemplateNotFound()
        row.name = template.name
        row.filename = template.filename
        row.content = template.content
        row.content_hash = template.hash
        self._session.flush()
        return _to_entity(row)

    def delete(self, template_id: int) -> None:
        row = self._session.get(TemplateModel, template_id)
        if row is None:
            raise TemplateNotFound()
        self._session.delete(row)
        self._session.flush()


def _to_entity(row: TemplateModel) -> Template:
    return Template(
        id=row.id,
        name=row.name,
        filename=row.filename,
        content=row.content,
        is_default=row.is_default,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
