"""BindVpnPeer - VPN-first onboarding, step 2.

Once the router answers on its tunnel address, the admin registers it as a
device (host IP = the peer's VPN IP) and this use case attaches the two rows.
Binding never re-configures the router: the tunnel is already up, so the only
thing missing is the ownership link the health checks and alerts rely on.

With no `device_id`, the device registered on the peer's `vpn_ip` is picked
automatically - that is the normal path, because the address is fixed by the
hub before the router exists.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.devices.domain.repositories.device_repository import DeviceRepository
from app.vpn.application.dto import VpnPeerDTO
from app.vpn.domain.exceptions import InvalidVpnPeer, VpnPeerAlreadyExists
from app.vpn.domain.exceptions import VpnPeerNotFound
from app.vpn.domain.repositories.vpn_peer_repository import VpnPeerRepository


@dataclass(frozen=True, slots=True)
class BindVpnPeerCommand:
    peer_id: int
    #: Optional: defaults to the device registered on the peer's VPN IP.
    device_id: int | None = None


class BindVpnPeerHandler:
    def __init__(
        self, *, peers: VpnPeerRepository, devices: DeviceRepository
    ) -> None:
        self._peers = peers
        self._devices = devices

    def handle(self, command: BindVpnPeerCommand) -> VpnPeerDTO:
        peer = self._peers.get(command.peer_id)
        if peer is None or peer.id is None:
            raise VpnPeerNotFound()
        if peer.device_id is not None:
            raise InvalidVpnPeer(
                f"{peer.router_name} is already bound to a device."
            )

        device = (
            self._devices.get(command.device_id)
            if command.device_id is not None
            else self._devices.get_by_host(peer.vpn_ip)
        )
        if device is None or device.id is None:
            raise InvalidVpnPeer(
                f"No device is registered on {peer.vpn_ip}. Add the router in "
                "Devices with that VPN IP as its host address, then bind again."
            )

        existing = self._peers.get_by_device(device.id)
        if existing is not None and existing.id != peer.id:
            raise VpnPeerAlreadyExists(
                f"{device.host_ip} is already tunnelled as {existing.vpn_ip}."
            )

        return VpnPeerDTO.from_entity(self._peers.bind(peer.id, device.id))
