"""Celery entry points of the RADIUS context.

`radius.check_health` is scheduled by Celery beat every
`RADIUS_STATUS_INTERVAL_SECONDS` (default 300s). It probes every configured
server with a Status-Server packet and persists ACTIVE / UNREACHABLE.
"""

from __future__ import annotations

from typing import Any

from app.celery.celery import celery
from app.core.config import get_settings
from app.radius.application.commands.check_radius_health import (
    CheckRadiusHealthHandler,
)
from app.radius.infrastructure.network.radius_pinger import RadiusPinger
from app.radius.infrastructure.persistence.sqlalchemy.radius_repo import (
    SqlAlchemyRadiusRepository,
)
from app.shared.persistence.base import session_scope


@celery.task(name="radius.check_health", bind=True)
def check_radius_health(self) -> dict[str, Any]:  # noqa: ANN001
    """Probe every RADIUS config; return a JSON-serialisable summary."""
    settings = get_settings()
    with session_scope() as session:
        handler = CheckRadiusHealthHandler(
            repository=SqlAlchemyRadiusRepository(session),
            pinger=RadiusPinger(timeout=settings.radius_status_timeout_seconds),
        )
        summary = handler.handle()

    return {
        "checked": summary.checked,
        "active": summary.active,
        "unreachable": summary.unreachable,
        "results": [
            {
                "config_id": item.config_id,
                "name": item.name,
                "server_ip": item.server_ip,
                "reachable": item.reachable,
                "status": item.status,
                "detail": item.detail,
                "checked_at": item.checked_at.isoformat(),
            }
            for item in summary.results
        ],
    }
