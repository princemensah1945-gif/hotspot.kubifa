"""SQLAlchemy mapping for `vpn_peers`.

One row per tunnelled router. Three uniqueness rules:

    * `device_id`  - a router has at most one tunnel (NULL = not bound yet)
    * `public_key` - the hub can never hold the same router key twice
    * `vpn_ip`     - two routers can never share a tunnel address
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

# Import the FK target so `vpn_peers.device_id` can resolve `devices.id` even
# when only the VPN modules are imported (e.g. the Celery health task).
from app.devices.infrastructure.persistence.sqlalchemy.models import (  # noqa: F401
    DeviceModel,
)
from app.shared.persistence.base import Base


class VpnPeerModel(Base):
    __tablename__ = "vpn_peers"
    __table_args__ = (
        UniqueConstraint("device_id", name="uq_vpn_peers_device"),
        UniqueConstraint("public_key", name="uq_vpn_peers_public_key"),
        UniqueConstraint("vpn_ip", name="uq_vpn_peers_vpn_ip"),
        Index("ix_vpn_peers_hub_client", "hub_client_id"),
        Index("ix_vpn_peers_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    #: NULL while the tunnel is still PENDING (VPN-first onboarding). MySQL
    #: allows many NULLs under a UNIQUE key, so pending peers do not collide.
    device_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("devices.id", ondelete="RESTRICT"),
        nullable=True,
    )
    router_name: Mapped[str] = mapped_column(String(120), nullable=False)
    #: wg-easy client id - the handle used to delete/fetch this peer.
    hub_client_id: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", server_default=text("''")
    )
    #: The ROUTER's public key (the hub's key lives in settings).
    public_key: Mapped[str] = mapped_column(String(128), nullable=False)
    #: Router address inside the tunnel (10.100.0.0/24 by default).
    vpn_ip: Mapped[str] = mapped_column(String(45), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="UNKNOWN", server_default=text("'UNKNOWN'")
    )
    last_handshake: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<VpnPeerModel id={self.id} device={self.device_id} ip={self.vpn_ip}>"
