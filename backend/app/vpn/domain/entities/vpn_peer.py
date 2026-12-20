"""VpnPeer aggregate + the hub's client record.

`VpnPeer` is what WE own: which device is tunnelled, its router public key, its
tunnel address and the last handshake we observed. The router's **private**
key is never stored here - the hub holds it and it is handed to the router
once during provisioning.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from datetime import datetime

from app.vpn.domain.exceptions import InvalidVpnPeer

CONNECTED = "CONNECTED"
DISCONNECTED = "DISCONNECTED"
UNKNOWN = "UNKNOWN"
#: Hub client exists, but no device row owns it yet (VPN-first onboarding).
PENDING = "PENDING"
STATUSES: frozenset[str] = frozenset({CONNECTED, DISCONNECTED, UNKNOWN, PENDING})

_MAX_NAME_LENGTH = 120
_MAX_KEY_LENGTH = 128


@dataclass(frozen=True, slots=True)
class HubClient:
    """One client as returned by the wg-easy container.

    `private_key` and `preshared_key` are used exactly once, to configure the
    router, and are never persisted.
    """

    id: str
    name: str
    address: str
    public_key: str
    private_key: str = ""
    preshared_key: str = ""
    latest_handshake: datetime | None = None
    enabled: bool = True


@dataclass(slots=True)
class VpnPeer:
    #: `None` until the tunnel is bound to a device (VPN-first onboarding).
    device_id: int | None
    router_name: str
    public_key: str
    vpn_ip: str
    hub_client_id: str = ""
    status: str = UNKNOWN
    last_handshake: datetime | None = None
    id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.router_name = (self.router_name or "").strip()
        self.public_key = (self.public_key or "").strip()
        self.hub_client_id = (self.hub_client_id or "").strip()
        self.status = (self.status or UNKNOWN).strip().upper()

        if not self.router_name:
            raise InvalidVpnPeer("A router name is required.")
        if len(self.router_name) > _MAX_NAME_LENGTH:
            raise InvalidVpnPeer(
                f"The router name must be at most {_MAX_NAME_LENGTH} characters."
            )
        if not self.public_key or len(self.public_key) > _MAX_KEY_LENGTH:
            raise InvalidVpnPeer("The WireGuard public key is missing or too long.")
        if self.status not in STATUSES:
            raise InvalidVpnPeer(
                "Status must be one of: " + ", ".join(sorted(STATUSES)) + "."
            )
        try:
            self.vpn_ip = str(ipaddress.ip_address((self.vpn_ip or "").strip()))
        except ValueError as exc:
            raise InvalidVpnPeer("The VPN address must be a valid IP address.") from exc

    # ----------------------------------------------------------- behaviour --
    @property
    def is_bound(self) -> bool:
        """True once a Device Registry row owns this tunnel."""
        return self.device_id is not None

    def bind(self, device_id: int) -> None:
        """Attach this tunnel to the device that now answers on `vpn_ip`."""
        if device_id <= 0:
            raise InvalidVpnPeer("A device is required to bind a tunnel.")
        if self.device_id is not None and self.device_id != device_id:
            raise InvalidVpnPeer(
                "This tunnel is already bound to another device."
            )
        self.device_id = device_id

    def record_health(self, *, status: str, last_handshake: datetime | None) -> None:
        self.status = status
        self.last_handshake = last_handshake
