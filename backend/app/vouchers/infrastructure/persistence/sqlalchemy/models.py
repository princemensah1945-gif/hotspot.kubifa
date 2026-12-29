"""SQLAlchemy mappings for vouchers and the FreeRADIUS tables we write.

The RADIUS tables are owned by FreeRADIUS (created by the MySQL init scripts),
not by Alembic. They are mapped here so provisioning can happen in the same
transaction as the voucher state change.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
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
        Index("ix_vouchers_status_expired_at", "status", "expired_at"),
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
    # Long RADIUS authorization key (kept under the legacy column name).
    hidden_username: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True
    )
    radius_username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    radius_password_encrypted: Mapped[str | None] = mapped_column(
        String(512), nullable=True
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
    #: Durable timestamp of the last explicit device switch (cooldown clock).
    last_switched_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    # Per-voucher device-switch secret (Fernet ciphertext; plain legacy
    # backfill fallback lives in `switch_secret`).
    switch_secret: Mapped[str] = mapped_column(
        String(16), nullable=False, default="", server_default=text("''")
    )
    switch_secret_enc: Mapped[str | None] = mapped_column(
        String(512), nullable=True
    )
    switch_secret_regenerated_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    switch_failed_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    switch_locked_until: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    trial_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Terminal expiry timestamp; the retention purge ages on this column.
    expired_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    after_trial_policy: Mapped[str | None] = mapped_column(String(16), nullable=True)

    # --- snapshot of the plan at generation time (immutable) ---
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
    max_devices: Mapped[int] = mapped_column(Integer, nullable=False)
    plan_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="PAID", server_default=text("'PAID'")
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
    fup_throttled_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )


class VoucherDeviceBindingModel(Base):
    __tablename__ = "voucher_device_bindings"
    __table_args__ = (
        Index("ix_voucher_bindings_voucher_state", "voucher_id", "state"),
        Index("ix_voucher_bindings_mac_state", "mac_address", "state"),
        Index("ix_voucher_bindings_branch_state", "branch_id", "state"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    voucher_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    branch_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mac_address: Mapped[str] = mapped_column(String(17), nullable=False)
    router_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    state: Mapped[str] = mapped_column(
        String(16), nullable=False, default="ACTIVE", server_default=text("'ACTIVE'")
    )
    bound_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    release_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TrialClaimModel(Base):
    __tablename__ = "trial_claims"
    __table_args__ = (
        UniqueConstraint(
            "plan_id",
            "branch_id",
            "mac_address",
            name="uq_trial_claims_plan_branch_mac",
        ),
        UniqueConstraint(
            "plan_id",
            "branch_id",
            "phone",
            name="uq_trial_claims_plan_branch_phone",
        ),
        Index("ix_trial_claims_voucher", "voucher_id"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    plan_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    branch_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    voucher_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    mac_address: Mapped[str] = mapped_column(String(17), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    trial_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    after_trial_policy: Mapped[str | None] = mapped_column(String(16), nullable=True)
    claimed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )


class VoucherHandoffTokenModel(Base):
    __tablename__ = "voucher_handoff_tokens"

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    token: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    voucher_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )


class TrialPhoneOtpModel(Base):
    __tablename__ = "trial_phone_otps"
    __table_args__ = (
        Index("ix_trial_otp_lookup", "phone", "plan_id", "branch_id"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    plan_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    branch_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mac_address: Mapped[str | None] = mapped_column(String(17), nullable=True)
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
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
