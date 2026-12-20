"""Alert aggregate root and state machine.

States:
  ACTIVE        -> raised, nobody has looked at it yet
  ACKNOWLEDGED  -> an admin has seen it and owns it
  SNOOZED       -> suppressed until `snoozed_until`
  RESOLVED      -> the condition cleared (manually or automatically)

Deduplication uses `dedup_key` (e.g. `device-offline:12`) and treats ACTIVE,
ACKNOWLEDGED and SNOOZED as open. A repeated event touches the open alert
instead of creating a duplicate.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from app.alerts.domain.exceptions import InvalidAlert, InvalidAlertTransition

CRITICAL = "CRITICAL"
WARNING = "WARNING"
INFO = "INFO"
SEVERITIES: frozenset[str] = frozenset({CRITICAL, WARNING, INFO})

ACTIVE = "ACTIVE"
ACKNOWLEDGED = "ACKNOWLEDGED"
SNOOZED = "SNOOZED"
RESOLVED = "RESOLVED"
STATUSES: frozenset[str] = frozenset(
    {ACTIVE, ACKNOWLEDGED, SNOOZED, RESOLVED}
)
OPEN_STATUSES: frozenset[str] = frozenset({ACTIVE, ACKNOWLEDGED, SNOOZED})

SOURCE_DEVICE_OFFLINE = "Device Offline"
SOURCE_HTML_MISMATCH = "HTML Mismatch"

_MAX_SOURCE_LENGTH = 64
_MAX_MESSAGE_LENGTH = 512


@dataclass(slots=True)
class Alert:
    id: int | None
    severity: str
    source: str
    message: str
    status: str = ACTIVE
    branch_id: int | None = None
    device_id: int | None = None
    dedup_key: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    acknowledged_at: datetime | None = None
    snoozed_until: datetime | None = None
    resolved_at: datetime | None = None
    last_seen_at: datetime | None = None

    def __post_init__(self) -> None:
        self.severity = (self.severity or "").strip().upper()
        self.source = (self.source or "").strip()
        self.message = (self.message or "").strip()
        self.status = (self.status or ACTIVE).strip().upper()
        self._validate()

    def _validate(self) -> None:
        if self.severity not in SEVERITIES:
            raise InvalidAlert(
                "Severity must be one of: " + ", ".join(sorted(SEVERITIES)) + "."
            )
        if self.status not in STATUSES:
            raise InvalidAlert(
                "Status must be one of: " + ", ".join(sorted(STATUSES)) + "."
            )
        if not self.source:
            raise InvalidAlert("Alert source is required.")
        if len(self.source) > _MAX_SOURCE_LENGTH:
            raise InvalidAlert(
                f"Alert source must be at most {_MAX_SOURCE_LENGTH} characters."
            )
        if not self.message:
            raise InvalidAlert("Alert message is required.")
        if len(self.message) > _MAX_MESSAGE_LENGTH:
            raise InvalidAlert(
                f"Alert message must be at most {_MAX_MESSAGE_LENGTH} characters."
            )

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES

    @property
    def is_resolved(self) -> bool:
        return self.status == RESOLVED

    @property
    def source_kind(self) -> str:
        """`device` for device-scoped alerts, otherwise `system`."""
        return "device" if self.device_id is not None else "system"

    def acknowledge(self, now: datetime) -> None:
        if self.status == RESOLVED:
            raise InvalidAlertTransition(
                "A resolved alert cannot be acknowledged."
            )
        if self.status == ACKNOWLEDGED:
            return
        self.status = ACKNOWLEDGED
        self.acknowledged_at = now
        self.snoozed_until = None
        self.updated_at = now

    def snooze(self, until: datetime, now: datetime) -> None:
        if self.status == RESOLVED:
            raise InvalidAlertTransition("A resolved alert cannot be snoozed.")
        if until <= now:
            raise InvalidAlert("Snooze duration must be in the future.")
        self.status = SNOOZED
        self.snoozed_until = until
        self.updated_at = now

    def resolve(self, now: datetime) -> None:
        if self.status == RESOLVED:
            return
        self.status = RESOLVED
        self.resolved_at = now
        self.snoozed_until = None
        self.updated_at = now

    def touch(self, now: datetime, message: str | None = None) -> None:
        """Record a repeat occurrence without changing the workflow state."""
        if self.status == RESOLVED:
            return
        if message:
            candidate = message.strip()
            if candidate and candidate != self.message:
                self.message = candidate[:_MAX_MESSAGE_LENGTH]
        self.last_seen_at = now
        self.updated_at = now

    def change(self, **changes: object) -> "Alert":
        return replace(self, **changes)
