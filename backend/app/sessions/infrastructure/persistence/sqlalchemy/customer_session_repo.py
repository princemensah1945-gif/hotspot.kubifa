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
           p.name AS plan_name
      FROM vouchers v
      LEFT JOIN branches b ON b.id = v.branch_id
      LEFT JOIN plans p ON p.id = v.plan_id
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

# Current, still-open sessions. RouterOS sends interim updates every 5 minutes
# (configured on the hotspot server profile), so these rows carry recent usage
# even when the router API cannot be reached. Grouped by MAC so the caller can
# exclude the current live session rather than double counting its counters.
_OPEN_ACCOUNTING_SQL = text(
    """
    SELECT r.callingstationid AS callingstationid,
           COALESCE(SUM(r.acctsessiontime), 0) AS acctsessiontime,
           COALESCE(SUM(r.acctinputoctets), 0) AS acctinputoctets,
           COALESCE(SUM(r.acctoutputoctets), 0) AS acctoutputoctets,
           MIN(r.acctstarttime) AS acctstarttime,
           MAX(r.acctupdatetime) AS acctupdatetime,
           MAX(r.framedipaddress) AS framedipaddress
      FROM radacct r
     WHERE r.username = :username
       AND r.acctstoptime IS NULL
     GROUP BY r.callingstationid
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

            username = voucher["radius_username"] or voucher["hidden_username"]
            acct = (
                connection.execute(_ACCOUNTING_SQL, {"username": username})
                .mappings()
                .first()
            )
            open_acct = (
                connection.execute(_OPEN_ACCOUNTING_SQL, {"username": username})
                .mappings()
                .all()
            )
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
        payload["acct"] = dict(acct) if acct is not None else None
        payload["open_acct"] = [dict(row) for row in open_acct]
        payload["active_bindings"] = [str(mac) for mac in binding_rows if mac]
        return payload
