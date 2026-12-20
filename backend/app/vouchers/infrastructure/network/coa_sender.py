"""pyrad adapter for RFC 5176 Disconnect-Request (CoA).

The port only needs `disconnect(username, device_ip)`: MikroTik terminates the
session whose RADIUS `User-Name` matches the voucher's hidden username. When
pyrad is missing or the NAS does not answer before the timeout, the method
returns False so the redemption gatekeeper rejects the sharing attempt.
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.core.config import get_settings

try:  # pyrad is optional at import time so the API boots without it
    from pyrad import packet
    from pyrad.client import Client
    from pyrad.dictionary import Dictionary
except ImportError:  # pragma: no cover - exercised only in stripped images
    packet = None  # type: ignore[assignment]
    Client = None  # type: ignore[assignment,misc]
    Dictionary = None  # type: ignore[assignment,misc]

logger = logging.getLogger(__name__)

_DICTIONARY_PATH = Path(__file__).with_name("radius_dictionary")

# RFC 5176 Disconnect-Request code.
_DISCONNECT_REQUEST = getattr(packet, "DisconnectRequest", 40) if packet else 40


class PyradCoaSender:
    def __init__(
        self,
        *,
        secret: str | None = None,
        port: int | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        settings = get_settings()
        self._secret = secret if secret is not None else settings.radius_shared_secret
        self._port = port or settings.radius_coa_port
        self._timeout = timeout_seconds or settings.radius_coa_timeout_seconds

    def disconnect(self, *, username: str, device_ip: str) -> bool:
        if not username or not device_ip:
            return False
        if not self._secret:
            logger.warning("CoA skipped: RADIUS_SHARED_SECRET is not configured.")
            return False
        if Client is None or Dictionary is None:  # pragma: no cover
            logger.warning("CoA skipped: pyrad is not installed.")
            return False

        try:
            client = Client(
                server=device_ip,
                secret=self._secret.encode("utf-8"),
                dict=Dictionary(str(_DICTIONARY_PATH)),
                authport=self._port,
            )
            client.socket.settimeout(self._timeout)
            request = client.CreateCoAPacket(code=_DISCONNECT_REQUEST)
            request.AddAttribute("User-Name", username)
            client.SendPacket(request)
            client.ReceivePacket()
        except Exception:  # timeout, unreachable NAS, malformed reply, ...
            logger.warning(
                "CoA disconnect failed for %s on %s", username, device_ip, exc_info=True
            )
            return False
        return True
