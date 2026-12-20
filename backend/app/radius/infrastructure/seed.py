"""First-boot seeding of the default RADIUS configuration.

The default row comes from `.env` (`RADIUS_SERVER_IP`, `RADIUS_SECRET` with a
fallback to `RADIUS_SHARED_SECRET`, ports). It is `is_default=True` and cannot
be deleted; editing it is allowed. A database that has not been migrated yet
never blocks boot.
"""

from __future__ import annotations

import logging

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.radius.domain.entities.radius_config import RadiusConfig
from app.radius.infrastructure.persistence.sqlalchemy.radius_repo import (
    SqlAlchemyRadiusRepository,
)
from app.shared.persistence.base import session_scope

logger = logging.getLogger(__name__)

DEFAULT_RADIUS_NAME = "Default RADIUS"


def ensure_radius_seeded() -> int:
    """Insert the default RADIUS config when missing; return 0 or 1."""
    settings = get_settings()

    try:
        with session_scope() as session:
            repository = SqlAlchemyRadiusRepository(session)
            if repository.get_by_name(DEFAULT_RADIUS_NAME) is not None:
                return 0

            repository.save(
                RadiusConfig(
                    name=DEFAULT_RADIUS_NAME,
                    server_ip=settings.radius_server_ip or "freeradius",
                    secret=settings.resolved_radius_secret,
                    auth_port=settings.radius_auth_port,
                    acct_port=settings.radius_acct_port,
                    is_default=True,
                )
            )
            logger.info("Seeded the default RADIUS configuration.")
            return 1
    except SQLAlchemyError:
        logger.warning(
            "RADIUS seed skipped: radius_configs is not queryable yet; "
            "run `alembic upgrade head`."
        )
        return 0
