"""Read model for the customer session page (`vouchers` + summed `radacct`)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.db import get_engine
from app.sessions.infrastructure.persistence.sqlalchemy.voucher_usage_repo import (
    SqlAlchemyVoucherUsageRepository,
)

_VOUCHER_SQL = text(
    """
    SELECT v.id,
           v.branch_id,
           v.code,
           v.hidden_username,
           v.radius_username,
           v.billing_cycle,
           v.duration,
           v.max_devices,
           v.data_limit_gb,
           v.used_at,
           v.expires_at,
           v.trial_expires_at,
           v.deactivated_at,
           v.status,
           v.mac_address,
           v.plan_type,
           b.name AS branch_name,
           b.location AS branch_location,
           b.branch_slug AS branch_slug,
           b.portal_key AS portal_key,
           p.name AS plan_name
      FROM vouchers v
      LEFT JOIN branches b ON b.id = v.branch_id
      LEFT JOIN plans p ON p.id = v.plan_id
     WHERE v.id = :voucher_id
     LIMIT 1
    """
)


_BINDINGS_SQL = text(
    """
    SELECT mac_address
      FROM voucher_device_bindings
     WHERE voucher_id = :voucher_id
       AND state = 'ACTIVE'
     ORDER BY bound_at ASC, id ASC
    """
)


class SqlAlchemyCustomerSessionReader:
    def __init__(self, engine: Engine | None = None) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        return self._engine or get_engine()

    def read(self, voucher_id: int) -> dict[str, Any] | None:
        with self.engine.connect() as connection:
            voucher = (
                connection.execute(_VOUCHER_SQL, {"voucher_id": voucher_id})
                .mappings()
                .first()
            )
            if voucher is None:
                return None

            # Canonical usage snapshot: identity resolution + accounting live
            # in one place, shared byte-for-byte with admin Live Sessions.
            usage = SqlAlchemyVoucherUsageRepository(
                connection=connection
            ).read(voucher_id)
            try:
                binding_rows = (
                    connection.execute(
                        _BINDINGS_SQL, {"voucher_id": voucher_id}
                    )
                    .scalars()
                    .all()
                )
            except Exception:  # noqa: BLE001 - legacy DBs before migration
                binding_rows = []

        payload = dict(voucher)
        payload["usage"] = usage
        payload["active_bindings"] = [str(mac) for mac in binding_rows if mac]
        return payload
