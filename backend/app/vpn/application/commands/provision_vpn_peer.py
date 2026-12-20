"""ProvisionVpnPeer - orchestrate the hub container and the MikroTik router.

Sequence:

    1. hub.create_client(name)            -> router keys + tunnel address
    2. router.configure_tunnel(...)       -> interface, peer, address, firewall
    3. peers.add(...)                     -> our record

If step 2 fails the hub client from step 1 is deleted again, so a failed
provisioning never leaves an orphan client (or a half-configured router) in
the way of a retry.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Protocol

from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.vpn.application.dto import VpnPeerDTO
from app.vpn.domain.entities.vpn_peer import HubClient, VpnPeer
from app.vpn.domain.exceptions import VpnError, VpnPeerAlreadyExists, VpnProvisioningFailed
from app.vpn.domain.repositories.vpn_peer_repository import VpnPeerRepository

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.devices.domain.entities.device import Device

logger = logging.getLogger(__name__)


class WireGuardHubPort(Protocol):
    """The wg-easy container, one method per REST call we need."""

    def create_client(self, name: str) -> HubClient: ...

    def delete_client(self, client_id: str) -> None: ...


class RouterVpnPort(Protocol):
    """WireGuard configuration on one MikroTik router (REST)."""

    def configure_tunnel(
        self,
        *,
        private_key: str,
        preshared_key: str,
        hub_public_key: str,
        hub_endpoint_host: str,
        hub_endpoint_port: int,
        vpn_ip: str,
        subnet: str,
        listen_port: int,
    ) -> None: ...

    def remove_tunnel(self) -> None: ...


RouterVpnFactory = Callable[["Device"], RouterVpnPort]


@dataclass(frozen=True, slots=True)
class ProvisionVpnPeerCommand:
    #: Devices context row - it already owns the router address and credentials.
    device_id: int
    #: Optional override; defaults to the device's public id.
    router_name: str = ""


class ProvisionVpnPeerHandler:
    def __init__(
        self,
        *,
        peers: VpnPeerRepository,
        devices: DeviceRepository,
        hub: WireGuardHubPort,
        router_factory: RouterVpnFactory,
        hub_public_key: str,
        hub_endpoint_host: str,
        hub_endpoint_port: int,
        subnet: str,
        router_listen_port: int,
    ) -> None:
        self._peers = peers
        self._devices = devices
        self._hub = hub
        self._router_factory = router_factory
        self._hub_public_key = (hub_public_key or "").strip()
        self._hub_endpoint_host = (hub_endpoint_host or "").strip()
        self._hub_endpoint_port = hub_endpoint_port
        self._subnet = subnet
        self._router_listen_port = router_listen_port

    def handle(self, command: ProvisionVpnPeerCommand) -> VpnPeerDTO:
        if not self._hub_public_key or not self._hub_endpoint_host:
            raise VpnError(
                "Set WG_HUB_PUBLIC_KEY and WG_HUB_ENDPOINT_HOST before provisioning."
            )

        device = self._devices.get(command.device_id)
        if device is None or device.id is None:
            raise DeviceNotFound()

        existing = self._peers.get_by_device(device.id)
        if existing is not None:
            raise VpnPeerAlreadyExists(
                f"{device.host_ip} is already tunnelled as {existing.vpn_ip}."
            )

        name = (command.router_name or device.public_id or device.host_ip).strip()

        # ---- 1. the hub owns key generation and address allocation ----------
        client = self._hub.create_client(name)

        # ---- 2. the router becomes a spoke --------------------------------
        try:
            router = self._router_factory(device)
            router.configure_tunnel(
                private_key=client.private_key,
                preshared_key=client.preshared_key,
                hub_public_key=self._hub_public_key,
                hub_endpoint_host=self._hub_endpoint_host,
                hub_endpoint_port=self._hub_endpoint_port,
                vpn_ip=client.address,
                subnet=self._subnet,
                listen_port=self._router_listen_port,
            )
        except Exception as exc:
            logger.exception(
                "VPN provisioning failed on router %s; rolling back hub client %s",
                device.host_ip,
                client.id,
            )
            self._rollback_hub(client)
            raise VpnProvisioningFailed(
                f"{device.host_ip} rejected the tunnel: {exc}"
            ) from exc

        # ---- 3. our record -------------------------------------------------
        peer = VpnPeer(
            device_id=device.id,
            router_name=name,
            public_key=client.public_key,
            vpn_ip=client.address,
            hub_client_id=client.id,
        )
        return VpnPeerDTO.from_entity(self._peers.add(peer))

    def _rollback_hub(self, client: HubClient) -> None:
        try:
            self._hub.delete_client(client.id)
        except Exception:  # noqa: BLE001 - rollback must never mask the cause
            logger.warning("Could not remove hub client %s during rollback", client.id)
