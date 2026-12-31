"""Read-only table definitions for the voucher/plan projection.

The owning contexts (`vouchers`, `plans`) already map these tables on the shared
`Base`. Registering them a second time would raise, so this module uses a
private `MetaData` and only the columns the session projection needs.
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
)

metadata = MetaData()

vouchers = Table(
    "vouchers",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("plan_id", BigInteger, nullable=False),
    Column("code", String(32), nullable=False),
    Column("hidden_username", String(64), nullable=False),
    Column("radius_username", String(64), nullable=True),
    Column("status", String(16), nullable=False),
    Column("mac_address", String(17), nullable=True),
    Column("used_at", DateTime, nullable=True),
    Column("expires_at", DateTime, nullable=True),
    Column("trial_expires_at", DateTime, nullable=True),
    Column("plan_type", String(16), nullable=True),
    Column("last_switched_at", DateTime, nullable=True),
    Column("duration", Integer, nullable=True),
    Column("billing_cycle", String(8), nullable=True),
    Column("expiry_days", Integer, nullable=True),
    Column("data_limit_gb", Numeric(12, 2), nullable=True),
    Column("fup_enabled", Boolean, nullable=False, default=False),
    Column("fup_throttled_at", DateTime, nullable=True),
    Column("created_at", DateTime, nullable=True),
)

plans = Table(
    "plans",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("name", String(128), nullable=False),
)
