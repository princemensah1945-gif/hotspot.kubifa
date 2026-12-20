"""CoA port: disconnect an active RADIUS session."""

from __future__ import annotations

from typing import Protocol


class CoaSenderPort(Protocol):
    """Hexagonal port for RFC 5176 Disconnect-Request packets."""

    def disconnect(self, *, username: str, device_ip: str) -> bool:
        """Return True when the NAS acknowledged the disconnect."""
        ...
