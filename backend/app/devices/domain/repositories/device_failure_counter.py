"""Consecutive-failure counter port used by the centralized health check."""

from __future__ import annotations

from typing import Protocol


class DeviceFailureCounter(Protocol):
    def increment(self, device_id: int, ttl_seconds: int) -> int:
        """Increment and return the current consecutive-failure count."""
        ...

    def reset(self, device_id: int) -> None:
        """Clear the counter after a successful check."""
        ...
