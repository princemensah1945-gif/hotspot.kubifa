"""CreateVpnPeer - VPN-first onboarding, step 1.

Nothing on the router is touched here: the branch router is behind NAT, so the
server cannot reach it yet. The hub generates the keys and the tunnel address,
the row is stored as PENDING, and an admin applies the generated script on the
router. Once the router answers on its tunnel address it is registered as a
device and the peer is bound to it (`BindVpnPeerHandler`).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.vpn.application.dto import VpnPeerDTO
from app.vpn.domain.entities.vpn_peer import PENDING, VpnPeer
from app.vpn.domain.exceptions import InvalidVpnPeer, VpnError
from app.vpn.domain.repositories.vpn_peer_repository import VpnPeerRepository

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.vpn.application.commands.provision_vpn_peer import WireGuardHubPort

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CreateVpnPeerCommand:
    router_name: str


class CreateVpnPeerHandler:
    """Hub client + PENDING row. The router is configured by the installer."""

    def __init__(
        self,
        *,
        peers: VpnPeerRepository,
        hub: "WireGuardHubPort",
        hub_public_key: str,
        hub_endpoint_host: str,
        hub_endpoint_port: int,
        subnet: str,
        router_listen_port: int,
    ) -> None:
        self._peers = peers
        self._hub = hub
        self._hub_public_key = (hub_public_key or "").strip()
        self._hub_endpoint_host = (hub_endpoint_host or "").strip()
        self._hub_endpoint_port = hub_endpoint_port
        self._subnet = subnet
        self._router_listen_port = router_listen_port

    def handle(self, command: CreateVpnPeerCommand) -> VpnPeerDTO:
        # Fail before touching the hub: without these the installer would get a
        # script that can never complete a handshake.
        if not self._hub_public_key or not self._hub_endpoint_host:
            raise VpnError(
                "Set WG_HUB_PUBLIC_KEY and WG_HUB_ENDPOINT_HOST before creating "
                "a tunnel."
            )

        name = (command.router_name or "").strip()
        if not name:
            raise InvalidVpnPeer(
                "A router name is required, e.g. the branch or site name."
            )

        client = self._hub.create_client(name)
        peer = VpnPeer(
            device_id=None,
            router_name=name,
            public_key=client.public_key,
            vpn_ip=client.address,
            hub_client_id=client.id,
            status=PENDING,
        )

        try:
            return VpnPeerDTO.from_entity(self._peers.add(peer))
        except Exception:
            # No row => no way to find this client again: drop it on the hub.
            try:
                self._hub.delete_client(client.id)
            except Exception:  # noqa: BLE001 - best effort rollback
                logger.warning("Could not roll back hub client %s", client.id)
            raise
