"""Celery task: trim the Incident Log.

The `alerts` table is the operational log rendered by the Alerts page. Every
router ping and every HTML comparison can raise an incident, so without a
retention window it grows forever.

This task deletes CLOSED incidents older than `ALERT_LOG_RETENTION_DAYS`
(default 30) and leaves open ones untouched - an ACTIVE, ACKNOWLEDGED or
SNOOZED incident is current state, not history, no matter how old it is.

Scheduled nightly by `beat_schedule`; also runnable on demand:

    celery -A app.celery.celery:celery call alerts.purge_incident_log
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from app.alerts.infrastructure.persistence.sqlalchemy.alert_repo import (
    SqlAlchemyAlertRepository,
)
from app.celery.celery import celery
from app.core.config import get_settings
from app.shared.clock import utcnow
from app.shared.persistence.base import session_scope

logger = logging.getLogger(__name__)


@celery.task(name="alerts.purge_incident_log", bind=True, max_retries=0)
def purge_incident_log(
    self,  # noqa: ANN001
    days: int | None = None,
) -> dict[str, Any]:
    """Delete closed incidents older than the configured retention window."""
    if days is None:
        days = get_settings().alert_log_retention_days
        if days <= 0:
            logger.info("Incident-log retention disabled (days=%s)", days)
            return {"days": days, "deleted": 0, "skipped": True}
    else:
        days = max(0, int(days))

    cutoff = utcnow() - timedelta(days=days)
    with session_scope() as session:
        deleted = SqlAlchemyAlertRepository(session).purge_closed_before(cutoff)

    logger.info(
        "Incident log: deleted %s closed incident(s) created before %s "
        "(retention %s day(s))",
        deleted,
        cutoff.isoformat(timespec="seconds"),
        days,
    )
    return {
        "days": days,
        "cutoff": cutoff.isoformat(timespec="seconds"),
        "deleted": deleted,
        "skipped": False,
    }
