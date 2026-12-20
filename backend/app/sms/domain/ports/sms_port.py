"""SMS domain port.

The Alerts context depends on this shape only; the provider-specific HTTP
contract lives in `app.sms.infrastructure.smsonlinegh_adapter`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class SmsResult:
    """Outcome of one delivery attempt (never raises for provider failures)."""

    ok: bool
    detail: str | None = None
    provider_id: str | None = None


class SmsPort(Protocol):
    def send(self, *, recipient: str, message: str) -> SmsResult:
        """Deliver a plain-text SMS; return a result instead of raising."""
        ...
