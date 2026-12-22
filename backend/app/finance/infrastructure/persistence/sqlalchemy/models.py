"""SQLAlchemy mapping for the Finance `transactions` ledger."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.persistence.base import Base


class TransactionModel(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        Index("ix_transactions_status_created", "status", "created_at"),
        Index("ix_transactions_plan_id", "plan_id"),
        Index("ix_transactions_paid_at", "paid_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    # ExpressPay's order/reference id - unique per payment attempt.
    express_pay_ref: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True
    )
    # Gross amount in pesewas; finance tracks no gateway fees.
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="GHS", server_default=text("'GHS'")
    )
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, default="PENDING", server_default=text("'PENDING'")
    )
    mac_address: Mapped[str | None] = mapped_column(String(17), nullable=True)
    plan_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    express_pay_token: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fulfillment_status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="PENDING",
        server_default=text("'PENDING'"),
    )
    voucher_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fulfilled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fulfillment_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    last_fulfillment_error: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"<TransactionModel id={self.id} ref={self.express_pay_ref!r} "
            f"status={self.status}>"
        )
