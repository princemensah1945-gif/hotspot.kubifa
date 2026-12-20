"""SQLAlchemy implementation of `AlertRepository`."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.alerts.domain.entities.alert import (
    OPEN_STATUSES,
    RESOLVED,
    Alert,
)
from app.alerts.domain.exceptions import AlertNotFound
from app.alerts.domain.repositories.alert_repository import AlertCounts
from app.alerts.infrastructure.persistence.sqlalchemy.models import AlertModel


class SqlAlchemyAlertRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ----------------------------------------------------------- mutations --
    def add(self, alert: Alert) -> Alert:
        row = AlertModel(
            branch_id=alert.branch_id,
            device_id=alert.device_id,
            severity=alert.severity,
            source=alert.source,
            message=alert.message,
            status=alert.status,
            dedup_key=alert.dedup_key,
            acknowledged_at=alert.acknowledged_at,
            snoozed_until=alert.snoozed_until,
            resolved_at=alert.resolved_at,
            last_seen_at=alert.last_seen_at,
            created_at=alert.created_at,
            updated_at=alert.updated_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_entity(row)

    def update(self, alert: Alert) -> Alert:
        if alert.id is None:
            raise AlertNotFound()
        row = self._session.get(AlertModel, alert.id)
        if row is None:
            raise AlertNotFound()
        row.branch_id = alert.branch_id
        row.device_id = alert.device_id
        row.severity = alert.severity
        row.source = alert.source
        row.message = alert.message
        row.status = alert.status
        row.dedup_key = alert.dedup_key
        row.acknowledged_at = alert.acknowledged_at
        row.snoozed_until = alert.snoozed_until
        row.resolved_at = alert.resolved_at
        row.last_seen_at = alert.last_seen_at
        row.updated_at = alert.updated_at
        self._session.flush()
        return _to_entity(row)

    def purge_closed_before(self, cutoff: datetime) -> int:
        """Delete closed incidents older than `cutoff` (open ones survive)."""
        result = self._session.execute(
            delete(AlertModel).where(
                AlertModel.created_at < cutoff,
                AlertModel.status.not_in(OPEN_STATUSES),
            )
        )
        self._session.flush()
        return int(result.rowcount or 0)

    # ------------------------------------------------------------- queries ---
    def get(self, alert_id: int) -> Alert | None:
        row = self._session.get(AlertModel, alert_id)
        return None if row is None else _to_entity(row)

    def list(
        self,
        *,
        severity: str | None,
        source: str | None,
        status: str | None,
        created_from: datetime | None,
        created_to: datetime | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Alert], int]:
        filters = _filters(
            severity=severity,
            source=source,
            status=status,
            created_from=created_from,
            created_to=created_to,
        )
        total = int(
            self._session.execute(
                select(func.count()).select_from(AlertModel).where(*filters)
            ).scalar_one()
        )
        rows = (
            self._session.execute(
                select(AlertModel)
                .where(*filters)
                .order_by(AlertModel.created_at.desc(), AlertModel.id.desc())
                .offset(offset)
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows], total

    def find_open(
        self,
        *,
        source: str,
        device_id: int | None,
        dedup_key: str | None,
    ) -> Alert | None:
        filters = [AlertModel.status.in_(OPEN_STATUSES), AlertModel.source == source]
        if dedup_key:
            filters.append(AlertModel.dedup_key == dedup_key)
        if device_id is not None:
            filters.append(AlertModel.device_id == device_id)
        row = (
            self._session.execute(
                select(AlertModel)
                .where(*filters)
                .order_by(AlertModel.created_at.desc(), AlertModel.id.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        return None if row is None else _to_entity(row)

    def list_open(
        self,
        *,
        source: str,
        device_id: int | None = None,
        dedup_key: str | None = None,
    ) -> list[Alert]:
        filters = [AlertModel.status.in_(OPEN_STATUSES), AlertModel.source == source]
        if dedup_key:
            filters.append(AlertModel.dedup_key == dedup_key)
        if device_id is not None:
            filters.append(AlertModel.device_id == device_id)
        rows = (
            self._session.execute(select(AlertModel).where(*filters))
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows]

    def counts(self, *, resolved_since: datetime) -> AlertCounts:
        unresolved_rows = self._session.execute(
            select(AlertModel.severity, func.count())
            .where(AlertModel.status.in_(OPEN_STATUSES))
            .group_by(AlertModel.severity)
        ).all()
        unresolved = {str(severity): int(count) for severity, count in unresolved_rows}
        resolved_today = int(
            self._session.execute(
                select(func.count())
                .select_from(AlertModel)
                .where(
                    AlertModel.status == RESOLVED,
                    AlertModel.resolved_at.is_not(None),
                    AlertModel.resolved_at >= resolved_since,
                )
            ).scalar_one()
        )
        return AlertCounts(
            critical=unresolved.get("CRITICAL", 0),
            warning=unresolved.get("WARNING", 0),
            info=unresolved.get("INFO", 0),
            resolved_today=resolved_today,
        )


def _filters(
    *,
    severity: str | None,
    source: str | None,
    status: str | None,
    created_from: datetime | None,
    created_to: datetime | None,
) -> list[object]:
    filters: list[object] = []
    if severity:
        filters.append(AlertModel.severity == severity.strip().upper())
    if source:
        filters.append(AlertModel.source == source.strip())
    if status:
        filters.append(AlertModel.status == status.strip().upper())
    if created_from is not None:
        filters.append(AlertModel.created_at >= created_from)
    if created_to is not None:
        filters.append(AlertModel.created_at < created_to)
    return filters


def _to_entity(row: AlertModel) -> Alert:
    return Alert(
        id=row.id,
        severity=row.severity,
        source=row.source,
        message=row.message,
        status=row.status,
        branch_id=row.branch_id,
        device_id=row.device_id,
        dedup_key=row.dedup_key,
        created_at=row.created_at,
        updated_at=row.updated_at,
        acknowledged_at=row.acknowledged_at,
        snoozed_until=row.snoozed_until,
        resolved_at=row.resolved_at,
        last_seen_at=row.last_seen_at,
    )
