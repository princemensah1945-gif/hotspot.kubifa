"""First-boot seeding of the six default hotspot templates.

Idempotent and non-destructive: a default file is inserted only when no row
with that file name exists. Editing a default template is therefore preserved
across restarts. A database that has not been migrated yet never blocks boot.
"""

from __future__ import annotations

import logging

from sqlalchemy.exc import SQLAlchemyError

from app.shared.persistence.base import session_scope
from app.shared.template_security import (
    TemplateSecurityError,
    validate_template_content,
)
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
                existing = repository.get_by_filename(template.filename)
                if existing is None:
                    repository.save(template)
                    created += 1
                    continue
                try:
                    validate_template_content(existing.content)
                except TemplateSecurityError:
                    # Replace legacy vulnerable shipped templates (raw
                    # RouterOS $(...) placeholders, scripts, etc.) with the
                    # current static defaults. Admin-edited safe templates are
                    # preserved.
                    existing.replace_content(template.content)
                    repository.save(existing)
                    logger.warning(
                        "Upgraded unsafe default template %s",
                        existing.filename,
                    )
    except SQLAlchemyError:
        logger.warning(
            "Template seed skipped: hotspot_templates is not queryable yet; "
            "run `alembic upgrade head`."
        )
        return 0

    if created:
        logger.info("Seeded %s default hotspot template(s).", created)
    return created
