"""SQLAlchemy mappings for the Devices context.

Two tables:

  * `devices` - owned by this context (created by Alembic revision 0005).
  * `nas`     - owned by FreeRADIUS; the DDL lives in
    `infra/mysql/init/01-radiusschema.sql` and the column names are fixed by
    FreeRADIUS' own queries. The mapping exists so the Devices context can
    keep the row in sync; it must never be "improved".
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.persistence.base import Base


class DeviceModel(Base):
    __tablename__ = "devices"
    __table_args__ = (
        UniqueConstraint("host_ip", name="uq_devices_host_ip"),
        Index("ix_devices_branch_id", "branch_id"),
        Index("ix_devices_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # Non-sequential identifier used in admin URLs; the PK stays internal.
    public_id: Mapped[str] = mapped_column(
        String(32), nullable=False, unique=True, index=True
    )
    branch_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Address the admin registered (public IP, VPN IP or LAN IP).
    host_ip: Mapped[str] = mapped_column(String(45), nullable=False)
    api_port: Mapped[int] = mapped_column(
        Integer, nullable=False, default=8728, server_default=text("8728")
    )
    # 'binary' (librouteros) or 'rest' (RouterOS 7 REST API).
    protocol: Mapped[str] = mapped_column(
        String(16), nullable=False, default="binary", server_default=text("'binary'")
    )
    os_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    # Fernet ciphertext (see app/shared/crypto.py) - never plaintext.
    password_encrypted: Mapped[str] = mapped_column(String(512), nullable=False)
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Shared RADIUS secret, mirrored into `nas.secret`.
    nas_secret: Mapped[str] = mapped_column(
        String(60), nullable=False, default="", server_default=text("''")
    )
    # ACTIVE / INACTIVE / UNREACHABLE.
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="INACTIVE", server_default=text("'INACTIVE'")
    )
    # PENDING / REGISTERED / MISMATCH / MISSING - state of the `nas` mirror.
    radius_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="PENDING", server_default=text("'PENDING'")
    )
    last_check: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Auto-discovery snapshot (JSON, replaced on every probe).
    discovered_lan_ips: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    discovered_hotspot_addresses: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    discovered_services: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    discovered_hotspot_subnets: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON, nullable=True, default=list
    )
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<DeviceModel id={self.id} host_ip={self.host_ip!r}>"


class InfrastructureDeviceModel(Base):
    """Downstream hardware linked under a branch's MikroTik router."""

    __tablename__ = "infrastructure_devices"
    __table_args__ = (
        UniqueConstraint("public_id", name="uq_infrastructure_devices_public_id"),
        UniqueConstraint(
            "branch_id",
            "static_ip",
            name="uq_infrastructure_branch_static_ip",
        ),
        Index("ix_infrastructure_branch_id", "branch_id"),
        Index("ix_infrastructure_status", "status"),
        Index("ix_infrastructure_parent_router", "parent_router_id"),
        Index("ix_infrastructure_parent_infra", "parent_infra_device_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    public_id: Mapped[str] = mapped_column(String(32), nullable=False)
    branch_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("branches.id", onupdate="CASCADE", ondelete="RESTRICT"),
        nullable=False,
    )
    parent_router_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("devices.id", onupdate="CASCADE", ondelete="CASCADE"),
        nullable=True,
    )
    parent_infra_device_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "infrastructure_devices.id", onupdate="CASCADE", ondelete="CASCADE"
        ),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    device_type: Mapped[str] = mapped_column(String(32), nullable=False)
    static_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="UNKNOWN", server_default=text("'UNKNOWN'")
    )
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_check: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"<InfrastructureDeviceModel id={self.id} name={self.name!r} "
            f"type={self.device_type!r}>"
        )


class NasModel(Base):
    """Standard FreeRADIUS `nas` table (DDL owned by the MySQL init script)."""

    __tablename__ = "nas"
    __table_args__ = (
        # FreeRADIUS' own schema names this index `nasname`; declaring it
        # explicitly keeps `alembic revision --autogenerate` diff-clean.
        Index("nasname", "nasname"),
        {"comment": "FreeRADIUS NAS clients"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nasname: Mapped[str] = mapped_column(String(128), nullable=False)
    shortname: Mapped[str | None] = mapped_column(String(32), nullable=True)
    type: Mapped[str] = mapped_column(
        String(30), nullable=False, default="other", server_default=text("'other'")
    )
    ports: Mapped[int | None] = mapped_column(Integer, nullable=True)
    secret: Mapped[str] = mapped_column(
        String(60), nullable=False, default="", server_default=text("''")
    )
    server: Mapped[str | None] = mapped_column(String(64), nullable=True)
    community: Mapped[str | None] = mapped_column(String(50), nullable=True)
    description: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        default="RADIUS Client",
        server_default=text("'RADIUS Client'"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<NasModel id={self.id} nasname={self.nasname!r}>"
