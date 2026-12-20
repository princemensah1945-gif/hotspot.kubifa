"""Alert domain service: deduplication, state transitions and SMS escalation."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from app.alerts.domain.entities.alert import (
    ACTIVE,
    CRITICAL,
    Alert,
)
from app.alerts.domain.exceptions import AlertNotFound, InvalidAlert
from app.alerts.domain.repositories.alert_repository import (
    AlertCounts,
    AlertRepository,
)
from app.shared.clock import utcnow
from app.sms.domain.ports.sms_port import SmsPort

logger = logging.getLogger(__name__)

_MAX_SNOOZE_MINUTES = 7 * 24 * 60
_MAX_SMS_LENGTH = 300


@dataclass(frozen=True, slots=True)
class AlertListing:
    items: list[Alert]
    total: int
    counts: AlertCounts


class AlertService:
    def __init__(
        self,
        *,
        repository: AlertRepository,
        sms: SmsPort | None = None,
        notify_phone: str = "",
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._repository = repository
        self._sms = sms
        self._notify_phone = (notify_phone or "").strip()
        self._clock = clock

    # --------------------------------------------------------------- writes --
    def create_or_dedup(
        self,
        *,
        severity: str,
        source: str,
        message: str,
        device_id: int | None = None,
        branch_id: int | None = None,
        dedup_key: str | None = None,
    ) -> tuple[Alert, bool]:
        """Create an alert, or touch the open alert for the same scope.

        Returns ``(alert, created)``. A repeat occurrence updates the existing
        message/last_seen_at but never creates a duplicate.
        """
        now = self._clock()
        clean_source = (source or "").strip()
        key = (dedup_key or f"{clean_source}:{device_id or 'global'}").strip()

        existing = self._repository.find_open(
            source=clean_source, device_id=device_id, dedup_key=key
        )
        if existing is not None:
            existing.touch(now, message)
            return self._repository.update(existing), False

        alert = Alert(
            id=None,
            severity=severity,
            source=clean_source,
            message=message,
            status=ACTIVE,
            branch_id=branch_id,
            device_id=device_id,
            dedup_key=key,
            created_at=now,
            updated_at=now,
            last_seen_at=now,
        )
        created = self._repository.add(alert)
        if created.severity == CRITICAL:
            self._notify_critical(created)
        return created, True

    def acknowledge(self, alert_id: int) -> Alert:
        alert = self._require(alert_id)
        alert.acknowledge(self._clock())
        return self._repository.update(alert)

    def snooze(self, alert_id: int, duration_minutes: int) -> Alert:
        minutes = int(duration_minutes)
        if minutes <= 0 or minutes > _MAX_SNOOZE_MINUTES:
            raise InvalidAlert(
                f"Snooze duration must be between 1 and {_MAX_SNOOZE_MINUTES} minutes."
            )
        now = self._clock()
        alert = self._require(alert_id)
        alert.snooze(now + timedelta(minutes=minutes), now)
        return self._repository.update(alert)

    def resolve(self, alert_id: int) -> Alert:
        alert = self._require(alert_id)
        alert.resolve(self._clock())
        return self._repository.update(alert)

    def auto_resolve(
        self,
        *,
        source: str,
        device_id: int | None = None,
        dedup_key: str | None = None,
    ) -> int:
        """Resolve every open alert matching the recovered condition."""
        now = self._clock()
        alerts = self._repository.list_open(
            source=source, device_id=device_id, dedup_key=dedup_key
        )
        resolved = 0
        for alert in alerts:
            if alert.status == "RESOLVED":
                continue
            alert.resolve(now)
            self._repository.update(alert)
            resolved += 1
        return resolved

    # ---------------------------------------------------------------- reads --
    def list(
        self,
        *,
        severity: str | None = None,
        source: str | None = None,
        status: str | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> AlertListing:
        items, total = self._repository.list(
            severity=severity,
            source=source,
            status=status,
            created_from=created_from,
            created_to=created_to,
            offset=offset,
            limit=limit,
        )
        now = self._clock()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        counts = self._repository.counts(resolved_since=today_start)
        return AlertListing(items=items, total=total, counts=counts)

    # --------------------------------------------------------------- helper --
    def _require(self, alert_id: int) -> Alert:
        alert = self._repository.get(alert_id)
        if alert is None:
            raise AlertNotFound()
        return alert

    def _notify_critical(self, alert: Alert) -> None:
        if self._sms is None or not self._notify_phone:
            return
        message = f"[{alert.severity}] {alert.source}: {alert.message}"
        try:
            result = self._sms.send(
                recipient=self._notify_phone,
                message=message[:_MAX_SMS_LENGTH],
            )
        except Exception:  # noqa: BLE001 - SMS must never break alerting
            logger.exception("SMS notification failed for alert %s", alert.id)
            return
        if not result.ok:
            logger.warning(
                "SMS notification for alert %s was not delivered: %s",
                alert.id,
                result.detail,
            )
