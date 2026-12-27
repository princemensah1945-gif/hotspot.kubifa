"""First-boot seeding of the six default hotspot templates.

Idempotent and non-destructive: a default file is inserted only when no row
with that file name exists. Editing a default template is therefore preserved
across restarts. A database that has not been migrated yet never blocks boot.
"""

from __future__ import annotations

import hashlib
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

# Hashes of previously shipped default pages that are superseded by this
# release. Only exact legacy content is upgraded; admin edits are preserved.
_LEGACY_DEFAULT_HASHES: dict[str, frozenset[str]] = {
    "login.html": frozenset(
        {"791d45c9afce99bff94d98244e77e459f895905ad041dc8464bff33f4a2b8cbf"}
    ),
    "status.html": frozenset(
        {"3e7a82ed7d08945af9581a7064bb02719390930a313f69b70f1a2f14a38df5d4"}
    ),
    "redirect.html": frozenset(
        {"7a42544e46bb225d933ba54acfe188ee8b2a0f0b28f62cbcc69da92f793d7a72"}
    ),
    "alogin.html": frozenset(
        {"ef28b5fd56de61dcc18c1daace22e9d9c808254ccd79ca9c0cbb79b803dc4596"}
    ),
}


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
                existing_hash = hashlib.sha256(
                    existing.content.encode("utf-8")
                ).hexdigest()
                if (
                    existing.is_default
                    and existing_hash
                    in _LEGACY_DEFAULT_HASHES.get(template.filename, frozenset())
                ):
                    existing.replace_content(template.content)
                    repository.save(existing)
                    logger.info(
                        "Upgraded legacy default template %s",
                        existing.filename,
                    )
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
