"""VpnPeer repository port."""

from __future__ import annotations

from typing import Protocol

from app.vpn.domain.entities.vpn_peer import VpnPeer


class VpnPeerRepository(Protocol):
    def list(self) -> list[VpnPeer]: ...

    def get(self, peer_id: int) -> VpnPeer | None: ...

    def get_by_device(self, device_id: int) -> VpnPeer | None: ...

    def add(self, peer: VpnPeer) -> VpnPeer:
        """Persist a new peer; raises `VpnPeerAlreadyExists` on a duplicate."""
        ...

    def update_health(
        self, peer_id: int, *, status: str, last_handshake: object
    ) -> VpnPeer:
        """Persist the observed status/handshake; raises `VpnPeerNotFound`."""
        ...

    def bind(self, peer_id: int, device_id: int) -> VpnPeer:
        """Attach a pending tunnel to a device; raises `VpnPeerNotFound`."""
        ...

    def delete(self, peer_id: int) -> None:
        """Remove the row; raises `VpnPeerNotFound`."""
        ...
