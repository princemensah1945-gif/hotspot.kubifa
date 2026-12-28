"""pyrad adapter for RFC 5176 Disconnect-Request (CoA).

The port only needs `disconnect(username, device_ip)`: MikroTik terminates the
session whose RADIUS `User-Name` matches the voucher's hidden username. When
pyrad is missing or the NAS does not answer before the timeout, the method
returns False so the redemption gatekeeper rejects the sharing attempt.
"""

from __future__ import annotations

import logging
import time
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

# RFC 5176 packet codes.
_DISCONNECT_REQUEST = getattr(packet, "DisconnectRequest", 40) if packet else 40
_DISCONNECT_ACK = getattr(packet, "DisconnectACK", 41) if packet else 41
_COA_REQUEST = getattr(packet, "CoARequest", 43) if packet else 43
_COA_ACK = getattr(packet, "CoAACK", 44) if packet else 44


class PyradCoaSender:
    def __init__(
        self,
        *,
        secret: str | None = None,
        port: int | None = None,
        timeout_seconds: float | None = None,
        max_attempts: int = 3,
        retry_delay_seconds: float = 0.25,
    ) -> None:
        settings = get_settings()
        self._secret = secret if secret is not None else settings.radius_shared_secret
        self._port = port or settings.radius_coa_port
        self._timeout = timeout_seconds or settings.radius_coa_timeout_seconds
        self._max_attempts = max(1, int(max_attempts))
        self._retry_delay = max(0.0, float(retry_delay_seconds))

    def disconnect(
        self,
        *,
        username: str,
        device_ip: str,
        mac_address: str | None = None,
    ) -> bool:
        extra = {"Calling-Station-Id": str(mac_address).upper()} if mac_address else None
        return self._send(
            code=_DISCONNECT_REQUEST,
            username=username,
            device_ip=device_ip,
            action="disconnect",
            extra=extra,
        )

    def change_rate_limit(
        self, *, username: str, device_ip: str, rate_limit: str
    ) -> bool:
        return self._send(
            code=_COA_REQUEST,
            username=username,
            device_ip=device_ip,
            action="rate-limit",
            extra={"Mikrotik-Rate-Limit": rate_limit},
        )

    def _send(
        self,
        *,
        code: int,
        username: str,
        device_ip: str,
        action: str,
        extra: dict[str, str] | None = None,
    ) -> bool:
        if not username or not device_ip:
            return False
        if not self._secret:
            logger.warning("CoA skipped: RADIUS_SHARED_SECRET is not configured.")
            return False
        if Client is None or Dictionary is None:  # pragma: no cover
            logger.warning("CoA skipped: pyrad is not installed.")
            return False

        expected = _DISCONNECT_ACK if code == _DISCONNECT_REQUEST else _COA_ACK
        last_error = "no reply"
        for attempt in range(1, self._max_attempts + 1):
            try:
                client = Client(
                    server=device_ip,
                    secret=self._secret.encode("utf-8"),
                    dict=Dictionary(str(_DICTIONARY_PATH)),
                    authport=self._port,
                    coaport=self._port,
                    retries=1,
                    timeout=self._timeout,
                )
                request = client.CreateCoAPacket(code=code)
                request.AddAttribute("User-Name", username)
                for name, value in (extra or {}).items():
                    request.AddAttribute(name, value)
                reply = client.SendPacket(request)
                if getattr(reply, "code", None) != expected:
                    last_error = (
                        f"reply code {getattr(reply, 'code', None)}, "
                        f"expected {expected}"
                    )
                elif not _verify_reply(request, reply):
                    last_error = "invalid authenticator or packet id"
                else:
                    return True
            except Exception as exc:  # timeout, unreachable NAS, malformed reply
                last_error = f"{type(exc).__name__}: {exc}"
            if attempt < self._max_attempts:
                logger.warning(
                    "CoA %s attempt %s/%s failed for %s on %s: %s; retrying",
                    action,
                    attempt,
                    self._max_attempts,
                    username,
                    device_ip,
                    last_error,
                )
                if self._retry_delay:
                    time.sleep(self._retry_delay)
        logger.warning(
            "CoA %s failed for %s on %s after %s attempt(s): %s",
            action,
            username,
            device_ip,
            self._max_attempts,
            last_error,
        )
        return False


def _verify_reply(request: object, reply: object) -> bool:
    """Validate packet id + Response Authenticator using pyrad when present."""
    verify = getattr(request, "VerifyReply", None)
    if callable(verify):
        try:
            return bool(verify(reply))
        except Exception:  # noqa: BLE001 - malformed/invalid reply
            return False
    # Test doubles without pyrad Packet.VerifyReply: match ids when present.
    # In production `Client.SendPacket()` has already verified the response
    # authenticator and packet id before returning the reply.
    request_id = getattr(request, "id", None)
    reply_id = getattr(reply, "id", None)
    if request_id is None or reply_id is None:
        return True
    return request_id == reply_id
