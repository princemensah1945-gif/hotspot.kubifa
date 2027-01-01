"""SQLAlchemy mapping for the canonical `branches` table."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    event,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.branches.domain.services.portal_identity import (
    generate_portal_key,
    slugify_branch_name,
)
from app.shared.persistence.base import Base


class BranchModel(Base):
    __tablename__ = "branches"
    __table_args__ = (
        Index("ix_branches_is_active", "is_active"),
        Index("ix_branches_branch_slug", "branch_slug"),
        UniqueConstraint("name", name="uq_branches_name"),
        UniqueConstraint("portal_key", name="uq_branches_portal_key"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    location: Mapped[str] = mapped_column(String(128), nullable=False)
    # Public portal URL identity: /<branch_slug>/<32-char portal_key>.
    branch_slug: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", server_default=text("''")
    )
    portal_key: Mapped[str] = mapped_column(
        String(32), nullable=False, default="", server_default=text("''")
    )
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default="UTC", server_default=text("'UTC'")
    )
    # Hotspot/branch IPv4 CIDR (e.g. 192.168.88.0/24). The first 20 usable
    # hosts after the gateway are reserved for infrastructure hardware.
    subnet: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # MikroTik/NAS address used by the RADIUS client definition.
    # NULL until a device reports it.
    device_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    # Client limit reported by the device; NULL means not known yet.
    max_clients: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Real WAN/backhaul capacity in Mbps (used for plan validation + PCQ).
    upload_capacity_mbps: Mapped[float | None] = mapped_column(
        Numeric(10, 2, asdecimal=False), nullable=True
    )
    download_capacity_mbps: Mapped[float | None] = mapped_column(
        Numeric(10, 2, asdecimal=False), nullable=True
    )
    # Per-branch PCQ queue types on the router (Mbps per user, 0 = no cap).
    pcq_download_rate: Mapped[float] = mapped_column(
        Numeric(10, 2, asdecimal=False),
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    pcq_upload_rate: Mapped[float] = mapped_column(
        Numeric(10, 2, asdecimal=False),
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    # Total PCQ buffer in KiB (50 KiB per expected concurrent user).
    pcq_total_limit_kib: Mapped[int] = mapped_column(
        Integer, nullable=False, default=15000, server_default=text("15000")
    )
    # ACTIVE / INACTIVE / UNKNOWN - derived from device connectivity.
    device_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="UNKNOWN", server_default=text("'UNKNOWN'")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<BranchModel id={self.id} name={self.name!r}>"


@event.listens_for(BranchModel, "before_insert")
def _populate_portal_identity(_mapper, _connection, target: BranchModel) -> None:
    """Ensure raw ORM inserts (tests/legacy code) also get a portal identity."""
    if not (target.branch_slug or "").strip():
        target.branch_slug = slugify_branch_name(target.name)
    if not (target.portal_key or "").strip():
        target.portal_key = generate_portal_key()
