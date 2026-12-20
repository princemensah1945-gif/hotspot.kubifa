"""SQLAlchemy mapping for `radius_configs`."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.persistence.base import Base


class RadiusConfigModel(Base):
    __tablename__ = "radius_configs"
    __table_args__ = (
        UniqueConstraint("name", name="uq_radius_configs_name"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    #: IPv4/IPv6 literal or host name of the RADIUS server.
    server_ip: Mapped[str] = mapped_column(String(253), nullable=False)
    #: Shared secret (admin-only API; needed to configure the router).
    secret: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    auth_port: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1812, server_default=text("1812")
    )
    acct_port: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1813, server_default=text("1813")
    )
    #: Seeded from .env; cannot be deleted (403), but can be edited.
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    #: ACTIVE / UNREACHABLE / UNKNOWN - refreshed by the Celery probe.
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="UNKNOWN", server_default=text("'UNKNOWN'")
    )
    last_checked: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<RadiusConfigModel id={self.id} name={self.name!r}>"
