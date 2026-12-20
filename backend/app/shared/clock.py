"""Time helpers.

Every persisted timestamp is naive UTC because MySQL ``DATETIME`` has no
timezone. Converting to local time is a presentation concern.
"""

from __future__ import annotations

from datetime import UTC, datetime


def utcnow() -> datetime:
    """Return the current time as a naive UTC datetime."""
    return datetime.now(UTC).replace(tzinfo=None)
