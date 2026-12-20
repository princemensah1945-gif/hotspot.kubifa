"""Application DTOs for the VPN context."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.vpn.application.router_config import RouterTunnelConfig
from app.vpn.domain.entities.vpn_peer import VpnPeer


@dataclass(frozen=True, slots=True)
class VpnPeerDTO:
    id: int
    #: `None` while the tunnel is PENDING (no device owns it yet).
    device_id: int | None
    router_name: str
    vpn_ip: str
    public_key: str
    hub_client_id: str
    status: str
    last_handshake: datetime | None
    created_at: datetime | None
    updated_at: datetime | None

    @classmethod
    def from_entity(cls, peer: VpnPeer) -> "VpnPeerDTO":
        if peer.id is None:
            raise ValueError("The peer must be persisted before it is returned.")
        return cls(
            id=peer.id,
            device_id=peer.device_id,
            router_name=peer.router_name,
            vpn_ip=peer.vpn_ip,
            public_key=peer.public_key,
            hub_client_id=peer.hub_client_id,
            status=peer.status,
            last_handshake=peer.last_handshake,
            created_at=peer.created_at,
            updated_at=peer.updated_at,
        )


@dataclass(frozen=True, slots=True)
class VpnHealthReport:
    checked: int
    connected: int
    disconnected: int
    alerts_raised: int
    alerts_resolved: int


@dataclass(frozen=True, slots=True)
class VpnPeerConfigDTO:
    """One-time router configuration (contains the tunnel's private key)."""

    peer_id: int
    router_name: str
    vpn_ip: str
    subnet: str
    listen_port: int
    hub_endpoint_host: str
    hub_endpoint_port: int
    #: Key the router MUST present; the hub only accepts this one.
    router_public_key: str
    routeros_script: str
    wireguard_conf: str

    @classmethod
    def from_config(
        cls, *, peer_id: int, config: "RouterTunnelConfig"
    ) -> "VpnPeerConfigDTO":
        return cls(
            peer_id=peer_id,
            router_name=config.router_name,
            vpn_ip=config.vpn_ip,
            subnet=config.subnet,
            listen_port=config.listen_port,
            hub_endpoint_host=config.hub_endpoint_host,
            hub_endpoint_port=config.hub_endpoint_port,
            router_public_key=config.router_public_key,
            routeros_script=config.to_routeros_script(),
            wireguard_conf=config.to_wireguard_conf(),
        )
