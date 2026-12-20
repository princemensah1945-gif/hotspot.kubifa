"""List every WireGuard peer (admin table)."""

from __future__ import annotations

from app.vpn.application.dto import VpnPeerDTO
from app.vpn.domain.repositories.vpn_peer_repository import VpnPeerRepository


class ListVpnPeersHandler:
    def __init__(self, repository: VpnPeerRepository) -> None:
        self._repository = repository

    def handle(self) -> list[VpnPeerDTO]:
        return [VpnPeerDTO.from_entity(peer) for peer in self._repository.list()]
