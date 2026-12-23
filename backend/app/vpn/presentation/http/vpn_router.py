"""VPN HTTP layer, mounted at `/api/v1/vpn`.

Two ways to bring a router onto the hub:

**VPN-first (production).** The router sits behind NAT, so it cannot be reached
until the tunnel exists. Nothing is pushed to it from here; the admin applies a
generated script instead:

    POST /vpn/peers                 create a PENDING peer (hub allocates keys+IP)
    GET  /vpn/peers/{id}/config     the RouterOS script / wg-quick conf to paste
    POST /vpn/peers/{id}/bind       attach the device registered on that VPN IP

**Device-first (lab / public IP).** When the router is reachable *before* the
tunnel (LAN testing, a port-forward or a public address), `POST /vpn/peers` with
a `device_id` configures the router over its REST API as before.

    GET    /vpn/peers          list peers with status and last handshake
    DELETE /vpn/peers/{id}     remove the tunnel from the hub and the router

Admin only. The hub container is never exposed through this API: no keys are
returned except inside the generated router configuration.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.admin.controller import get_current_admin
from app.core.config import get_settings
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
    SqlAlchemyDeviceRepository,
)
from app.shared.persistence.dependencies import get_db
from app.vpn.application.commands.bind_vpn_peer import (
    BindVpnPeerCommand,
    BindVpnPeerHandler,
)
from app.vpn.application.commands.create_vpn_peer import (
    CreateVpnPeerCommand,
    CreateVpnPeerHandler,
)
from app.vpn.application.commands.get_vpn_peer_config import (
    GetVpnPeerConfigCommand,
    GetVpnPeerConfigHandler,
)
from app.vpn.application.commands.provision_vpn_peer import (
    ProvisionVpnPeerCommand,
    ProvisionVpnPeerHandler,
)
from app.vpn.application.commands.remove_vpn_peer import (
    RemoveVpnPeerCommand,
    RemoveVpnPeerHandler,
)
from app.vpn.application.dto import VpnPeerDTO
from app.vpn.application.queries.list_vpn_peers import ListVpnPeersHandler
from app.vpn.domain.repositories.vpn_peer_repository import VpnPeerRepository
from app.vpn.infrastructure.network.mikrotik_vpn_adapter import (
    MikroTikVpnAdapterFactory,
)
from app.vpn.infrastructure.network.wireguard_hub_adapter import WireGuardHubAdapter
from app.vpn.infrastructure.persistence.sqlalchemy.vpn_peer_repo import (
    SqlAlchemyVpnPeerRepository,
)

router = APIRouter(prefix="/vpn", tags=["vpn"])


# ------------------------------------------------------------ composition ---
def get_peer_repository(session: Session = Depends(get_db)) -> VpnPeerRepository:
    return SqlAlchemyVpnPeerRepository(session)


def get_device_repository(session: Session = Depends(get_db)) -> DeviceRepository:
    return SqlAlchemyDeviceRepository(session)


def get_router_factory() -> MikroTikVpnAdapterFactory:
    return MikroTikVpnAdapterFactory.from_settings(get_settings())


def get_hub() -> Iterator[WireGuardHubAdapter]:
    settings = get_settings()
    adapter = WireGuardHubAdapter(
        base_url=settings.wg_hub_url,
        username=settings.wg_hub_username,
        password=settings.wg_hub_password,
        timeout=settings.wg_hub_timeout_seconds,
    )
    try:
        yield adapter
    finally:
        adapter.close()


def get_list_handler(
    peers: VpnPeerRepository = Depends(get_peer_repository),
) -> ListVpnPeersHandler:
    return ListVpnPeersHandler(peers)


def get_provision_handler(
    peers: VpnPeerRepository = Depends(get_peer_repository),
    devices: DeviceRepository = Depends(get_device_repository),
    hub: WireGuardHubAdapter = Depends(get_hub),
    router_factory: MikroTikVpnAdapterFactory = Depends(get_router_factory),
) -> ProvisionVpnPeerHandler:
    settings = get_settings()
    return ProvisionVpnPeerHandler(
        peers=peers,
        devices=devices,
        hub=hub,
        router_factory=router_factory,
        hub_public_key=settings.wg_hub_public_key,
        hub_endpoint_host=settings.wg_hub_endpoint_host,
        hub_endpoint_port=settings.wg_hub_endpoint_port,
        subnet=settings.wg_vpn_subnet,
        router_listen_port=settings.wg_router_listen_port,
    )


def get_create_handler(
    peers: VpnPeerRepository = Depends(get_peer_repository),
    hub: WireGuardHubAdapter = Depends(get_hub),
) -> CreateVpnPeerHandler:
    settings = get_settings()
    return CreateVpnPeerHandler(
        peers=peers,
        hub=hub,
        hub_public_key=settings.wg_hub_public_key,
        hub_endpoint_host=settings.wg_hub_endpoint_host,
        hub_endpoint_port=settings.wg_hub_endpoint_port,
        subnet=settings.wg_vpn_subnet,
        router_listen_port=settings.wg_router_listen_port,
    )


def get_config_handler(
    peers: VpnPeerRepository = Depends(get_peer_repository),
    hub: WireGuardHubAdapter = Depends(get_hub),
) -> GetVpnPeerConfigHandler:
    settings = get_settings()
    return GetVpnPeerConfigHandler(
        peers=peers,
        hub=hub,
        hub_public_key=settings.wg_hub_public_key,
        hub_endpoint_host=settings.wg_hub_endpoint_host,
        hub_endpoint_port=settings.wg_hub_endpoint_port,
        subnet=settings.wg_vpn_subnet,
        router_listen_port=settings.wg_router_listen_port,
    )


def get_bind_handler(
    peers: VpnPeerRepository = Depends(get_peer_repository),
    devices: DeviceRepository = Depends(get_device_repository),
) -> BindVpnPeerHandler:
    return BindVpnPeerHandler(peers=peers, devices=devices)


def get_remove_handler(
    peers: VpnPeerRepository = Depends(get_peer_repository),
    devices: DeviceRepository = Depends(get_device_repository),
    hub: WireGuardHubAdapter = Depends(get_hub),
    router_factory: MikroTikVpnAdapterFactory = Depends(get_router_factory),
) -> RemoveVpnPeerHandler:
    return RemoveVpnPeerHandler(
        peers=peers,
        devices=devices,
        hub=hub,
        router_factory=router_factory,
    )


# -------------------------------------------------------------- contracts ---
class VpnPeerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    #: `None` while the peer is PENDING and no device owns it.
    device_id: int | None
    router_name: str
    vpn_ip: str
    public_key: str
    hub_client_id: str
    status: str
    last_handshake: datetime | None
    created_at: datetime | None
    updated_at: datetime | None


class VpnPeerConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    peer_id: int
    router_name: str
    vpn_ip: str
    subnet: str
    listen_port: int
    hub_endpoint_host: str
    hub_endpoint_port: int
    router_public_key: str
    routeros_script: str
    wireguard_conf: str


class ProvisionVpnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    #: Optional label; required for VPN-first (no `device_id`).
    router_name: str = Field(default="", max_length=120)
    #: Device-first only: the router is reachable now, so it is configured here.
    device_id: int | None = Field(default=None, gt=0)


class BindVpnPeerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Optional: defaults to the device registered on the peer's VPN IP.
    device_id: int | None = Field(default=None, gt=0)


def _peer_response(dto: VpnPeerDTO) -> VpnPeerResponse:
    return VpnPeerResponse.model_validate(dto)


# ----------------------------------------------------------------- routes ---
@router.get(
    "/peers",
    response_model=list[VpnPeerResponse],
    dependencies=[Depends(get_current_admin)],
    summary="List WireGuard peers",
)
def list_peers(
    handler: ListVpnPeersHandler = Depends(get_list_handler),
) -> list[VpnPeerResponse]:
    return [_peer_response(dto) for dto in handler.handle()]


@router.post(
    "/peers",
    response_model=VpnPeerResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_admin)],
    summary="Create a tunnel: VPN-first (pending) or device-first (provisioned)",
)
def provision_peer(
    payload: ProvisionVpnRequest,
    create_handler: CreateVpnPeerHandler = Depends(get_create_handler),
    provision_handler: ProvisionVpnPeerHandler = Depends(get_provision_handler),
) -> VpnPeerResponse:
    if payload.device_id is None:
        return _peer_response(
            create_handler.handle(
                CreateVpnPeerCommand(router_name=payload.router_name)
            )
        )
    return _peer_response(
        provision_handler.handle(
            ProvisionVpnPeerCommand(
                device_id=payload.device_id,
                router_name=payload.router_name,
            )
        )
    )


@router.get(
    "/peers/{peer_id}/config",
    response_model=VpnPeerConfigResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Router script / WireGuard conf for a peer (contains its private key)",
)
def peer_config(
    peer_id: int,
    handler: GetVpnPeerConfigHandler = Depends(get_config_handler),
) -> VpnPeerConfigResponse:
    return VpnPeerConfigResponse.model_validate(
        handler.handle(GetVpnPeerConfigCommand(peer_id=peer_id))
    )


@router.post(
    "/peers/{peer_id}/bind",
    response_model=VpnPeerResponse,
    dependencies=[Depends(get_current_admin)],
    summary="Attach a pending tunnel to the device registered on its VPN IP",
)
def bind_peer(
    peer_id: int,
    payload: BindVpnPeerRequest | None = None,
    handler: BindVpnPeerHandler = Depends(get_bind_handler),
) -> VpnPeerResponse:
    return _peer_response(
        handler.handle(
            BindVpnPeerCommand(
                peer_id=peer_id,
                device_id=None if payload is None else payload.device_id,
            )
        )
    )


@router.delete(
    "/peers/{peer_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(get_current_admin)],
    summary="Remove the tunnel from the hub and the router",
)
def remove_peer(
    peer_id: int,
    handler: RemoveVpnPeerHandler = Depends(get_remove_handler),
) -> Response:
    handler.handle(RemoveVpnPeerCommand(peer_id=peer_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
