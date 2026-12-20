"""SQLAlchemy mapping for the operational `alerts` table.

The table predates this context (it was created by the MySQL init script), so
the legacy primary key `alert_id` is mapped to the entity's `id`. The `kind`
column is renamed to `source` by migration 0009 and `severity` becomes a
case-preserving VARCHAR storing CRITICAL/WARNING/INFO.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.persistence.base import Base


class AlertModel(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        Index("ix_alerts_branch_created", "branch_id", "created_at"),
        Index("ix_alerts_device_status", "device_id", "status"),
        Index("ix_alerts_source_status", "source", "status"),
        Index("ix_alerts_dedup_key", "dedup_key"),
        Index("ix_alerts_radacctid", "radacctid"),
    )

    id: Mapped[int] = mapped_column(
        "alert_id", BigInteger, primary_key=True, autoincrement=True
    )
    branch_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    device_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    radacctid: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    severity: Mapped[str] = mapped_column(
        String(16), nullable=False, default="INFO", server_default=text("'INFO'")
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="ACTIVE",
        server_default=text("'ACTIVE'"),
    )
    dedup_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"<AlertModel id={self.id} severity={self.severity!r} "
            f"source={self.source!r} status={self.status!r}>"
        )
