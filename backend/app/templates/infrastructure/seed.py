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
        {
            "791d45c9afce99bff94d98244e77e459f895905ad041dc8464bff33f4a2b8cbf",
            "80e449ea3f1104f97e6589f1d9651830f6955f08b65d06452b7d64d029b06e44",
            "4e345a9d7d0dbcac172f8c852f336ae376ab3281c9b72aad83f2b71ea97d41fb",
            "cd094dbf6629f404c313eb19ee2f6716412cd82b62db4a56bc78055538a61477",
        }
    ),
    "error.html": frozenset(
        {
            "7cbccd04458a83abb4e8f412d94d93cf36611fe7fd92ff685fe7d02eadce978f",
            "70622ea48986464fcc5d5423359e5e6b8441ba374ef3635c42f12385b3cf09d6",
            "687f42cbcb78ab18f735f96f443dae407a5ab0f2f253ded9cabd1a8224698886",
        }
    ),
    "logout.html": frozenset(
        {
            "6b68ec5b05723c9869f857d13cc2408cd42301c603ca06728bc3973d916584a6",
            "36c73a181e2cc1654d104c395237ddaf005be95afccb7ae44227f6b7cd67905e",
            "2fa6cd7a51e0bbc152d999820536c05c0148b5072e8649e490cf5d35b7f642c4",
        }
    ),
    "status.html": frozenset(
        {
            "3e7a82ed7d08945af9581a7064bb02719390930a313f69b70f1a2f14a38df5d4",
            "6f0410b916cbb4adfc66b45c21861852bf106ad0c9b91045a730ef265db836ad",
            "d0d7ed1c9df82bb9616aecddc27b1041060d660c1aeefbf63474ef22872a2f3a",
        }
    ),
    "redirect.html": frozenset(
        {
            "7a42544e46bb225d933ba54acfe188ee8b2a0f0b28f62cbcc69da92f793d7a72",
            "e86ac1521338e5eccd38e0bc1d082deb4a95d19d9f29c88e5735568e152485cd",
            "ceed8b7c6bb9719b74e73b704822fc59021fcd1d5f3d1bb768827a8afb0a69f7",
        }
    ),
    "alogin.html": frozenset(
        {
            "ef28b5fd56de61dcc18c1daace22e9d9c808254ccd79ca9c0cbb79b803dc4596",
            "0ab551ed7b1d41ef70fc736457770f1028bedc7693da1dabc0c94b28a7364d59",
            "1ed0f92a270dff31ae3b8ef556a6f44748db44b9414df5ffd863059a36b090d0",
            "5ae89f6559c44609fbacc876fc9c064d8e167ebe0436141013a987e096bb1918",
            "0592f19b5db24d7f8fa2a0be8a71d00dc3aba9ccfb98e2de8b8869402ef244b1",
        }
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
