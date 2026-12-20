"""Read model for the customer session page (`vouchers` + `radacct`).

Two small, index-friendly queries instead of a join: the voucher row carries the
plan snapshot, the accounting row carries what the customer actually consumed.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.db import get_engine

_VOUCHER_SQL = text(
    """
    SELECT v.branch_id,
           v.code,
           v.hidden_username,
           v.billing_cycle,
           v.duration,
           v.max_devices,
           v.used_at,
           v.expires_at,
           v.status
      FROM vouchers v
     WHERE v.mac_address = :mac
       AND v.status IN ('USED', 'LOCKED')
     ORDER BY (v.used_at IS NULL), v.used_at DESC, v.id DESC
     LIMIT 1
    """
)

_ACCOUNTING_SQL = text(
    """
    SELECT r.acctsessiontime,
           r.acctinputoctets,
           r.acctoutputoctets,
           r.acctstarttime,
           r.acctstoptime,
           r.framedipaddress
      FROM radacct r
     WHERE r.username = :username
     ORDER BY r.radacctid DESC
     LIMIT 1
    """
)


class SqlAlchemyCustomerSessionReader:
    def __init__(self, engine: Engine | None = None) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        return self._engine or get_engine()

    def read(self, mac_address: str) -> dict[str, Any] | None:
        with self.engine.connect() as connection:
            voucher = (
                connection.execute(_VOUCHER_SQL, {"mac": mac_address})
                .mappings()
                .first()
            )
            if voucher is None:
                return None

            acct = (
                connection.execute(
                    _ACCOUNTING_SQL, {"username": voucher["hidden_username"]}
                )
                .mappings()
                .first()
            )

        payload = dict(voucher)
        payload["acct"] = dict(acct) if acct is not None else None
        return payload
