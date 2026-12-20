"""First-boot seeding of the six default hotspot templates.

Idempotent and non-destructive: a default file is inserted only when no row
with that file name exists. Editing a default template is therefore preserved
across restarts. A database that has not been migrated yet never blocks boot.
"""

from __future__ import annotations

import logging

from sqlalchemy.exc import SQLAlchemyError

from app.shared.persistence.base import session_scope
from app.templates.infrastructure.file_system.template_loader import (
    TemplateFileLoader,
)
from app.templates.infrastructure.persistence.sqlalchemy.template_repo import (
    SqlAlchemyTemplateRepository,
)

logger = logging.getLogger(__name__)


def ensure_templates_seeded(loader: TemplateFileLoader | None = None) -> int:
    """Insert any missing default template; return how many were created."""
    source = loader or TemplateFileLoader()
    created = 0

    try:
        with session_scope() as session:
            repository = SqlAlchemyTemplateRepository(session)
            for template in source.load_defaults():
                if repository.get_by_filename(template.filename) is not None:
                    continue
                repository.save(template)
                created += 1
    except SQLAlchemyError:
        logger.warning(
            "Template seed skipped: hotspot_templates is not queryable yet; "
            "run `alembic upgrade head`."
        )
        return 0

    if created:
        logger.info("Seeded %s default hotspot template(s).", created)
    return created
