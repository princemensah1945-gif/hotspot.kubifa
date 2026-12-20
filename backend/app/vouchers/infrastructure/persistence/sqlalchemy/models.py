"""SQLAlchemy mappings for vouchers and the FreeRADIUS tables we write.

The RADIUS tables are owned by FreeRADIUS (created by the MySQL init scripts),
not by Alembic. They are mapped here so provisioning can happen in the same
transaction as the voucher state change.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.persistence.base import Base
from app.vouchers.domain.entities.voucher import VoucherStatus

voucher_status_enum = Enum(
    VoucherStatus,
    name="voucher_status",
    validate_strings=True,
)


class VoucherBatchModel(Base):
    __tablename__ = "voucher_batches"
    __table_args__ = (
        Index("ix_voucher_batches_plan_id", "plan_id"),
        Index("ix_voucher_batches_branch_id", "branch_id"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    branch_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    plan_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("plans.id", ondelete="RESTRICT"),
        nullable=False,
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Admin email; deliberately not a cross-context foreign key.
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )


class VoucherModel(Base):
    __tablename__ = "vouchers"
    __table_args__ = (
        Index("ix_vouchers_branch_id_status", "branch_id", "status"),
        Index("ix_vouchers_plan_id_status", "plan_id", "status"),
        Index("ix_vouchers_status_locked_at", "status", "locked_at"),
        Index("ix_vouchers_mac_address", "mac_address"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    branch_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("voucher_batches.id", ondelete="SET NULL"),
        nullable=True,
    )
    plan_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("plans.id", ondelete="RESTRICT"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    # Last 5 characters of `code`; unique RADIUS authorization key.
    hidden_username: Mapped[str] = mapped_column(
        String(8), nullable=False, unique=True
    )
    status: Mapped[VoucherStatus] = mapped_column(
        voucher_status_enum,
        nullable=False,
        server_default=text("'UNUSED'"),
    )
    # Canonical AA:BB:CC:DD:EE:FF form; the provisioner converts it.
    mac_address: Mapped[str | None] = mapped_column(String(17), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # --- snapshot of the plan at generation time (immutable) ---
    billing_cycle: Mapped[str] = mapped_column(String(8), nullable=False)
    duration: Mapped[int] = mapped_column(Integer, nullable=False)
    upload_speed_mbps: Mapped[int] = mapped_column(Integer, nullable=False)
    download_speed_mbps: Mapped[int] = mapped_column(Integer, nullable=False)
    max_devices: Mapped[int] = mapped_column(Integer, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )


class VoucherTransactionModel(Base):
    """Every redemption attempt - see `domain/entities/voucher_transaction.py`."""

    __tablename__ = "voucher_transactions"
    __table_args__ = (
        Index("ix_voucher_tx_occurred", "occurred_at"),
        Index("ix_voucher_tx_plan_occurred", "plan_id", "occurred_at"),
        Index("ix_voucher_tx_result_occurred", "result", "occurred_at"),
        Index("ix_voucher_tx_code", "code"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    # Deliberately no foreign keys: the audit row must survive a plan rename,
    # a batch cleanup or a voucher deletion. Values are snapshots.
    voucher_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    branch_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    plan_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    plan_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    mac_address: Mapped[str | None] = mapped_column(String(17), nullable=True)
    amount_minor: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, server_default=text("'GHS'")
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    payment_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )


# ------------------------------------------------------------- FreeRADIUS ---
class RadCheckModel(Base):
    __tablename__ = "radcheck"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    attribute: Mapped[str] = mapped_column(String(64), nullable=False)
    op: Mapped[str] = mapped_column(String(2), nullable=False, default="==")
    value: Mapped[str] = mapped_column(String(253), nullable=False)


class RadReplyModel(Base):
    __tablename__ = "radreply"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    attribute: Mapped[str] = mapped_column(String(64), nullable=False)
    op: Mapped[str] = mapped_column(String(2), nullable=False, default="=")
    value: Mapped[str] = mapped_column(String(253), nullable=False)


class RadUserGroupModel(Base):
    __tablename__ = "radusergroup"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    groupname: Mapped[str] = mapped_column(String(64), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class RadGroupReplyModel(Base):
    __tablename__ = "radgroupreply"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    groupname: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    attribute: Mapped[str] = mapped_column(String(64), nullable=False)
    op: Mapped[str] = mapped_column(String(2), nullable=False, default="=")
    value: Mapped[str] = mapped_column(String(253), nullable=False)


class RadGroupCheckModel(Base):
    __tablename__ = "radgroupcheck"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    groupname: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    attribute: Mapped[str] = mapped_column(String(64), nullable=False)
    op: Mapped[str] = mapped_column(String(2), nullable=False, default="==")
    value: Mapped[str] = mapped_column(String(253), nullable=False)
