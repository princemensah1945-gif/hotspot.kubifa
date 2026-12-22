"""Read model for the customer session page (`vouchers` + summed `radacct`)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.db import get_engine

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
           v.used_at,
           v.expires_at,
           v.trial_expires_at,
           v.deactivated_at,
           v.status,
           v.mac_address,
           v.plan_type
      FROM vouchers v
     WHERE v.id = :voucher_id
     LIMIT 1
    """
)

_ACCOUNTING_SQL = text(
    """
    SELECT COALESCE(SUM(r.acctsessiontime), 0) AS acctsessiontime,
           COALESCE(SUM(r.acctinputoctets), 0) AS acctinputoctets,
           COALESCE(SUM(r.acctoutputoctets), 0) AS acctoutputoctets,
           MIN(r.acctstarttime) AS acctstarttime,
           MAX(r.acctstoptime) AS acctstoptime,
           MAX(r.framedipaddress) AS framedipaddress
      FROM radacct r
     WHERE r.username = :username
       AND r.acctstoptime IS NOT NULL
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

            username = voucher["radius_username"] or voucher["hidden_username"]
            acct = (
                connection.execute(_ACCOUNTING_SQL, {"username": username})
                .mappings()
                .first()
            )

        payload = dict(voucher)
        payload["acct"] = dict(acct) if acct is not None else None
        return payload
