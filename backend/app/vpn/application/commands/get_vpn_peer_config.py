"""GetVpnPeerConfig - rebuild the router script for an existing peer.

The private key is not stored by us; it is read back from the hub's client
configuration on demand. That means a factory-reset router can be re-onboarded
from the VPN page without deleting the peer (and without losing the address).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from app.vpn.application.dto import VpnPeerConfigDTO
from app.vpn.application.router_config import RouterTunnelConfig
from app.vpn.domain.exceptions import VpnError, VpnPeerNotFound
from app.vpn.domain.repositories.vpn_peer_repository import VpnPeerRepository

if TYPE_CHECKING:  # pragma: no cover - typing only
    pass


class ClientKeyReader(Protocol):
    def read_client_keys(self, client_id: str) -> tuple[str, str]:
        """Return `(private_key, preshared_key)` for a hub client."""
        ...


@dataclass(frozen=True, slots=True)
class GetVpnPeerConfigCommand:
    peer_id: int


class GetVpnPeerConfigHandler:
    def __init__(
        self,
        *,
        peers: VpnPeerRepository,
        hub: ClientKeyReader,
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

    def handle(self, command: GetVpnPeerConfigCommand) -> VpnPeerConfigDTO:
        peer = self._peers.get(command.peer_id)
        if peer is None or peer.id is None:
            raise VpnPeerNotFound()
        if not peer.hub_client_id:
            raise VpnError(
                f"{peer.router_name} has no hub client; recreate the tunnel."
            )
        if not self._hub_public_key or not self._hub_endpoint_host:
            raise VpnError(
                "Set WG_HUB_PUBLIC_KEY and WG_HUB_ENDPOINT_HOST before "
                "regenerating a tunnel configuration."
            )

        private_key, preshared_key = self._hub.read_client_keys(peer.hub_client_id)
        if not private_key:
            raise VpnError(
                "The hub did not expose the private key for this client; "
                "delete the tunnel and create it again."
            )

        return VpnPeerConfigDTO.from_config(
            peer_id=peer.id,
            config=RouterTunnelConfig(
                router_name=peer.router_name,
                vpn_ip=peer.vpn_ip,
                subnet=self._subnet,
                listen_port=self._router_listen_port,
                private_key=private_key,
                preshared_key=preshared_key,
                hub_public_key=self._hub_public_key,
                hub_endpoint_host=self._hub_endpoint_host,
                hub_endpoint_port=self._hub_endpoint_port,
                router_public_key=peer.public_key,
            ),
        )
