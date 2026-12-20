"""RemoveVpnPeer - container client + router objects + our row.

Cleanup is best-effort on both sides: an unreachable router must not prevent
the admin from deleting the record (otherwise the row is stuck forever), but a
failure is logged so the operator can finish the router side by hand.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from app.devices.domain.repositories.device_repository import DeviceRepository
from app.vpn.domain.exceptions import VpnPeerNotFound
from app.vpn.domain.repositories.vpn_peer_repository import VpnPeerRepository

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.devices.domain.entities.device import Device
    from app.vpn.application.commands.provision_vpn_peer import (
        RouterVpnPort,
        WireGuardHubPort,
    )

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RemoveVpnPeerCommand:
    peer_id: int


class RemoveVpnPeerHandler:
    def __init__(
        self,
        *,
        peers: VpnPeerRepository,
        devices: DeviceRepository,
        hub: "WireGuardHubPort",
        router_factory: Callable[["Device"], "RouterVpnPort"],
    ) -> None:
        self._peers = peers
        self._devices = devices
        self._hub = hub
        self._router_factory = router_factory

    def handle(self, command: RemoveVpnPeerCommand) -> None:
        peer = self._peers.get(command.peer_id)
        if peer is None or peer.id is None:
            raise VpnPeerNotFound()

        if peer.hub_client_id:
            try:
                self._hub.delete_client(peer.hub_client_id)
            except Exception:  # noqa: BLE001 - already gone is fine
                logger.warning(
                    "Hub client %s could not be deleted; continuing",
                    peer.hub_client_id,
                )

        device = (
            self._devices.get(peer.device_id)
            if peer.device_id is not None
            else None
        )
        if device is not None:
            try:
                self._router_factory(device).remove_tunnel()
            except Exception:  # noqa: BLE001 - router may be offline
                logger.warning(
                    "Could not remove the tunnel from %s; remove wg-cloud by hand",
                    device.host_ip,
                )

        self._peers.delete(peer.id)
