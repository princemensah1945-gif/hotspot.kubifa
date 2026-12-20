"""RADIUS Status-Server prober (RFC 5997 + RFC 3579).

Sends a Status-Server *Request* (packet code 12) over UDP and treats any reply
as proof the server is up. Two things RFC 5997 requires are easy to miss:

  * the request authenticator is
    `MD5(code + identifier + length + 16 zero octets + attributes + secret)`;
  * the request **MUST** include a Message-Authenticator attribute (type 80),
    computed as HMAC-MD5 over the packet with that attribute zeroed. Servers
    silently ignore Status-Server requests without it.

No third-party dependency: `socket` + `hmac` + `hashlib` + `struct` are enough
for a one packet probe, which keeps the Celery task light.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import socket
import struct
from dataclasses import dataclass

STATUS_SERVER_CODE = 12
MESSAGE_AUTHENTICATOR_TYPE = 80
_HEADER = struct.Struct("!BBH")  # code, identifier, length
#: Code (1) + identifier (1) + length (2) + authenticator (16).
_HEADER_BYTES = 20
_MAX_DATAGRAM = 4096
_ZERO_AUTHENTICATOR = b"\x00" * 16


@dataclass(frozen=True, slots=True)
class RadiusProbeResult:
    reachable: bool
    detail: str


class RadiusPinger:
    def __init__(self, *, timeout: float = 3.0) -> None:
        self._timeout = timeout

    def ping(
        self, *, server_ip: str, secret: str, port: int = 1812
    ) -> RadiusProbeResult:
        """Return whether the server answered a Status-Server request."""
        if not secret:
            return RadiusProbeResult(
                reachable=False, detail="No shared secret configured."
            )

        packet = build_status_server_packet(secret)

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(self._timeout)
        try:
            sock.sendto(packet, (server_ip, port))
            data, _ = sock.recvfrom(_MAX_DATAGRAM)
        except socket.timeout:
            return RadiusProbeResult(
                reachable=False,
                detail=f"No Status-Server reply from {server_ip}:{port} "
                f"within {self._timeout:.1f}s.",
            )
        except OSError as exc:
            return RadiusProbeResult(
                reachable=False,
                detail=f"Cannot reach {server_ip}:{port}: {exc}",
            )
        finally:
            sock.close()

        if len(data) < _HEADER.size:
            return RadiusProbeResult(
                reachable=False, detail="Received a truncated RADIUS reply."
            )
        return RadiusProbeResult(
            reachable=True, detail=f"Status-Server reply from {server_ip}:{port}."
        )


def build_status_server_packet(secret: str) -> bytes:
    """Build an RFC 5997 Status-Server request with Message-Authenticator."""
    secret_bytes = secret.encode("utf-8")
    identifier = os.urandom(1)[0]

    # Attribute with a zeroed 16-byte Message-Authenticator value.
    zeroed_attributes = struct.pack(
        "!BB", MESSAGE_AUTHENTICATOR_TYPE, 18
    ) + _ZERO_AUTHENTICATOR
    # The Length field covers the 20-byte header plus every attribute.
    length = _HEADER_BYTES + len(zeroed_attributes)
    header = _HEADER.pack(STATUS_SERVER_CODE, identifier, length)

    # RFC 2865 Request Authenticator, computed with the zeroed attribute.
    request_authenticator = hashlib.md5(
        header + _ZERO_AUTHENTICATOR + zeroed_attributes + secret_bytes
    ).digest()

    # RFC 3579 Message-Authenticator = HMAC-MD5 over the packet.
    message_authenticator = hmac.new(
        secret_bytes,
        header + request_authenticator + zeroed_attributes,
        hashlib.md5,
    ).digest()
    attributes = struct.pack(
        "!BB", MESSAGE_AUTHENTICATOR_TYPE, 18
    ) + message_authenticator

    return header + request_authenticator + attributes
