"""SQLAlchemy mapping for the `plans` table."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.persistence.base import Base


class PlanModel(Base):
    __tablename__ = "plans"
    __table_args__ = (Index("ix_plans_branch_id", "branch_id"),)

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    branch_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    # Money in minor units (e.g. pesewas). Never a float.
    price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="GHS", server_default=text("'GHS'")
    )
    billing_cycle: Mapped[str] = mapped_column(String(8), nullable=False)
    duration: Mapped[int] = mapped_column(Integer, nullable=False)
    expiry_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30, server_default=text("30")
    )
    upload_speed_mbps: Mapped[float] = mapped_column(
        Numeric(10, 2, asdecimal=False), nullable=False
    )
    download_speed_mbps: Mapped[float] = mapped_column(
        Numeric(10, 2, asdecimal=False), nullable=False
    )
    max_devices: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    plan_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="PAID", server_default=text("'PAID'")
    )
    after_trial_policy: Mapped[str] = mapped_column(
        String(16), nullable=False, default="CUT_OFF", server_default=text("'CUT_OFF'")
    )
    trial_daily_cap: Mapped[int] = mapped_column(
        Integer, nullable=False, default=50, server_default=text("50")
    )
    trial_cooldown_hours: Mapped[int] = mapped_column(
        Integer, nullable=False, default=24, server_default=text("24")
    )
    idle_timeout_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_limit_gb: Mapped[float | None] = mapped_column(
        Numeric(12, 2, asdecimal=False), nullable=True
    )
    burst_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    burst_multiplier: Mapped[int | None] = mapped_column(Integer, nullable=True)
    burst_upload_mbps: Mapped[float | None] = mapped_column(
        Numeric(10, 2, asdecimal=False), nullable=True
    )
    burst_download_mbps: Mapped[float | None] = mapped_column(
        Numeric(10, 2, asdecimal=False), nullable=True
    )
    burst_threshold_upload_mbps: Mapped[float | None] = mapped_column(
        Numeric(10, 2, asdecimal=False), nullable=True
    )
    burst_threshold_download_mbps: Mapped[float | None] = mapped_column(
        Numeric(10, 2, asdecimal=False), nullable=True
    )
    burst_time_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fup_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    fup_trigger_gb: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fup_reduced_upload_mbps: Mapped[float | None] = mapped_column(
        Numeric(10, 2, asdecimal=False), nullable=True
    )
    fup_reduced_download_mbps: Mapped[float | None] = mapped_column(
        Numeric(10, 2, asdecimal=False), nullable=True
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
        return f"<PlanModel id={self.id} name={self.name!r} active={self.is_active}>"
