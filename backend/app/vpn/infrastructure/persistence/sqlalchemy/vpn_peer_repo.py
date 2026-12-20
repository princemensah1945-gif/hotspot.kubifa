"""SQLAlchemy implementation of `VpnPeerRepository`."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.vpn.domain.entities.vpn_peer import VpnPeer
from app.vpn.domain.exceptions import VpnPeerAlreadyExists, VpnPeerNotFound
from app.vpn.infrastructure.persistence.sqlalchemy.models import VpnPeerModel


class SqlAlchemyVpnPeerRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ------------------------------------------------------------ commands --
    def add(self, peer: VpnPeer) -> VpnPeer:
        model = VpnPeerModel(
            device_id=peer.device_id,
            router_name=peer.router_name,
            hub_client_id=peer.hub_client_id,
            public_key=peer.public_key,
            vpn_ip=peer.vpn_ip,
            status=peer.status,
            last_handshake=peer.last_handshake,
        )
        self._session.add(model)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise VpnPeerAlreadyExists() from exc
        return _to_entity(model)

    def update_health(
        self, peer_id: int, *, status: str, last_handshake: datetime | None
    ) -> VpnPeer:
        model = self._session.get(VpnPeerModel, peer_id)
        if model is None:
            raise VpnPeerNotFound()
        model.status = status
        model.last_handshake = last_handshake
        self._session.flush()
        return _to_entity(model)

    def bind(self, peer_id: int, device_id: int) -> VpnPeer:
        model = self._session.get(VpnPeerModel, peer_id)
        if model is None:
            raise VpnPeerNotFound()
        model.device_id = device_id
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise VpnPeerAlreadyExists() from exc
        return _to_entity(model)

    def delete(self, peer_id: int) -> None:
        model = self._session.get(VpnPeerModel, peer_id)
        if model is None:
            raise VpnPeerNotFound()
        self._session.delete(model)
        self._session.flush()

    # ------------------------------------------------------------- queries --
    def list(self) -> list[VpnPeer]:
        rows = (
            self._session.execute(
                select(VpnPeerModel).order_by(VpnPeerModel.router_name.asc())
            )
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows]

    def get(self, peer_id: int) -> VpnPeer | None:
        model = self._session.get(VpnPeerModel, peer_id)
        return _to_entity(model) if model is not None else None

    def get_by_device(self, device_id: int) -> VpnPeer | None:
        model = (
            self._session.execute(
                select(VpnPeerModel).where(VpnPeerModel.device_id == device_id)
            )
            .scalars()
            .first()
        )
        return _to_entity(model) if model is not None else None


def _to_entity(model: VpnPeerModel) -> VpnPeer:
    return VpnPeer(
        id=model.id,
        device_id=model.device_id,
        router_name=model.router_name,
        hub_client_id=model.hub_client_id,
        public_key=model.public_key,
        vpn_ip=model.vpn_ip,
        status=model.status,
        last_handshake=model.last_handshake,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )
