"""SQLAlchemy implementation of the canonical voucher-usage repository.

Identity resolution happens here once: a voucher's accounting may live under
`radius_username`, `hidden_username`, the raw voucher code, or any RADIUS
username provisioned for that code prefix in `radcheck` / `radusergroup`.
All `radacct` rows for those identities are fetched with a single grouped
query and folded into a `VoucherUsageSnapshot`.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.db import get_engine
from app.sessions.domain.entities.voucher_usage import (
    ClosedUsage,
    OpenUsage,
    VoucherUsageSnapshot,
)
from app.sessions.domain.services.usage import canonical_usage_mac

logger = logging.getLogger(__name__)

_Executor = Session | Connection

_VOUCHER_IDENTITY_SQL = text(
    """
    SELECT id, code, hidden_username, radius_username
      FROM vouchers
     WHERE id IN :ids
    """
).bindparams(bindparam("ids", expanding=True))

_RADIUS_USERNAMES_SQL = text(
    """
    SELECT username
      FROM radcheck
     WHERE UPPER(username) = :code
        OR UPPER(username) LIKE :prefix
    UNION
    SELECT username
      FROM radusergroup
     WHERE UPPER(username) = :code
        OR UPPER(username) LIKE :prefix
    """
)

# One grouped query covers every closed and still-open row for all vouchers in
# the batch: completed rows aggregate into totals, open rows stay split by
# Calling-Station-Id so the caller can focus the live connection / other MACs.
_ACCOUNTING_SQL = text(
    """
    SELECT r.username AS username,
           r.callingstationid AS callingstationid,
           CASE WHEN r.acctstoptime IS NULL THEN 1 ELSE 0 END AS is_open,
           COALESCE(SUM(r.acctsessiontime), 0) AS acctsessiontime,
           COALESCE(SUM(r.acctinputoctets), 0) AS acctinputoctets,
           COALESCE(SUM(r.acctoutputoctets), 0) AS acctoutputoctets,
           MIN(r.acctstarttime) AS acctstarttime,
           MAX(r.acctupdatetime) AS acctupdatetime,
           MAX(r.acctstoptime) AS acctstoptime,
           MAX(r.framedipaddress) AS framedipaddress,
           MAX(r.nasipaddress) AS nasipaddress
      FROM radacct r
     WHERE r.username IN :usernames
     GROUP BY r.username,
              r.callingstationid,
              CASE WHEN r.acctstoptime IS NULL THEN 1 ELSE 0 END
    """
).bindparams(bindparam("usernames", expanding=True))


class SqlAlchemyVoucherUsageRepository:
    def __init__(
        self,
        *,
        session: Session | None = None,
        connection: Connection | None = None,
        engine: Engine | None = None,
    ) -> None:
        self._session = session
        self._connection = connection
        self._engine = engine

    def read(self, voucher_id: int) -> VoucherUsageSnapshot | None:
        return self.read_many([int(voucher_id)]).get(int(voucher_id))

    def read_many(
        self, voucher_ids: Sequence[int]
    ) -> dict[int, VoucherUsageSnapshot]:
        ids = sorted({int(value) for value in voucher_ids})
        if not ids:
            return {}
        if self._session is not None:
            return self._read_with(self._session, ids)
        if self._connection is not None:
            return self._read_with(self._connection, ids)
        engine = self._engine or get_engine()
        with engine.connect() as connection:
            return self._read_with(connection, ids)

    # ---------------------------------------------------------------- helper --
    def _read_with(
        self, executor: _Executor, voucher_ids: list[int]
    ) -> dict[int, VoucherUsageSnapshot]:
        voucher_rows = (
            executor.execute(_VOUCHER_IDENTITY_SQL, {"ids": voucher_ids})
            .mappings()
            .all()
        )
        if not voucher_rows:
            return {}

        usernames_by_id: dict[int, set[str]] = {}
        for row in voucher_rows:
            voucher_id = int(row["id"])
            names = {
                str(value).strip()
                for value in (
                    row["radius_username"],
                    row["hidden_username"],
                    row["code"],
                )
                if value is not None and str(value).strip()
            }
            code = str(row["code"] or "").strip()
            if code:
                names |= _matching_radius_usernames(executor, code)
            usernames_by_id[voucher_id] = names

        usernames_to_vouchers: dict[str, set[int]] = {}
        for voucher_id, names in usernames_by_id.items():
            for name in names:
                usernames_to_vouchers.setdefault(name, set()).add(voucher_id)

        all_usernames = sorted(usernames_to_vouchers)
        accounting_rows = (
            executor.execute(
                _ACCOUNTING_SQL, {"usernames": all_usernames}
            )
            .mappings()
            .all()
            if all_usernames
            else []
        )

        builders: dict[int, dict[str, Any]] = {
            int(row["id"]): {
                "closed_in": 0,
                "closed_out": 0,
                "closed_seconds": 0,
                "closed_started": None,
                "closed_stopped": None,
                "closed_client_ip": None,
                "open": {},
            }
            for row in voucher_rows
        }
        for row in accounting_rows:
            username = str(row["username"] or "")
            voucher_ids_for_name = usernames_to_vouchers.get(username)
            if not voucher_ids_for_name:
                continue
            for voucher_id in voucher_ids_for_name:
                builder = builders[voucher_id]
                if _is_open(row):
                    _accumulate_open(builder["open"], row)
                else:
                    _accumulate_closed(builder, row)

        snapshots: dict[int, VoucherUsageSnapshot] = {}
        for row in voucher_rows:
            voucher_id = int(row["id"])
            builder = builders[voucher_id]
            snapshots[voucher_id] = VoucherUsageSnapshot(
                voucher_id=voucher_id,
                usernames=tuple(sorted(usernames_by_id[voucher_id])),
                closed=ClosedUsage(
                    bytes_in=builder["closed_in"],
                    bytes_out=builder["closed_out"],
                    seconds=builder["closed_seconds"],
                    started_at=builder["closed_started"],
                    stopped_at=builder["closed_stopped"],
                    client_ip=builder["closed_client_ip"],
                ),
                open_by_mac={
                    mac: OpenUsage(
                        mac=mac,
                        bytes_in=acc["bytes_in"],
                        bytes_out=acc["bytes_out"],
                        seconds=acc["seconds"],
                        started_at=acc["started_at"],
                        latest_at=acc["latest_at"],
                        client_ip=acc["client_ip"],
                        nas_ip=acc["nas_ip"],
                    )
                    for mac, acc in builder["open"].items()
                },
            )
        return snapshots


def _matching_radius_usernames(executor: _Executor, code: str) -> set[str]:
    """Legacy/third-form usernames provisioned for a voucher code prefix."""
    normalised = code.upper()
    try:
        rows = executor.execute(
            _RADIUS_USERNAMES_SQL,
            {"code": normalised, "prefix": f"{normalised}%"},
        ).scalars().all()
    except SQLAlchemyError:
        # Older/dev databases may predate the FreeRADIUS tables; direct
        # voucher columns still resolve the normal identities.
        logger.debug(
            "Could not resolve RADIUS usernames for voucher code %s",
            code,
            exc_info=True,
        )
        return set()
    return {str(value).strip() for value in rows if str(value or "").strip()}


def _is_open(row: Any) -> bool:
    return bool(int(row["is_open"] or 0))


def _accumulate_closed(builder: dict[str, Any], row: Any) -> None:
    builder["closed_in"] += max(0, int(row["acctinputoctets"] or 0))
    builder["closed_out"] += max(0, int(row["acctoutputoctets"] or 0))
    builder["closed_seconds"] += max(0, int(row["acctsessiontime"] or 0))
    builder["closed_started"] = _min_dt(
        builder["closed_started"], row["acctstarttime"]
    )
    builder["closed_stopped"] = _max_dt(
        builder["closed_stopped"], row["acctstoptime"]
    )
    if builder["closed_client_ip"] is None:
        candidate = _text_or_none(row["framedipaddress"])
        if candidate:
            builder["closed_client_ip"] = candidate


def _accumulate_open(open_rows: dict[str, dict[str, Any]], row: Any) -> None:
    mac = canonical_usage_mac(row["callingstationid"])
    acc = open_rows.setdefault(
        mac,
        {
            "bytes_in": 0,
            "bytes_out": 0,
            "seconds": 0,
            "started_at": None,
            "latest_at": None,
            "client_ip": None,
            "nas_ip": None,
        },
    )
    acc["bytes_in"] += max(0, int(row["acctinputoctets"] or 0))
    acc["bytes_out"] += max(0, int(row["acctoutputoctets"] or 0))
    acc["seconds"] += max(0, int(row["acctsessiontime"] or 0))
    started = _as_datetime(row["acctstarttime"])
    acc["started_at"] = _min_dt(acc["started_at"], started)
    latest = _as_datetime(row["acctupdatetime"]) or started
    acc["latest_at"] = _max_dt(acc["latest_at"], latest)
    if acc["client_ip"] is None:
        candidate = _text_or_none(row["framedipaddress"])
        if candidate:
            acc["client_ip"] = candidate
    if acc["nas_ip"] is None:
        candidate = _text_or_none(row["nasipaddress"])
        if candidate:
            acc["nas_ip"] = candidate


def _text_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text_value = str(value).strip()
    return text_value or None


def _as_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return datetime.fromisoformat(stripped.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _comparable(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _min_dt(current: datetime | None, candidate: Any) -> datetime | None:
    value = _as_datetime(candidate)
    if value is None:
        return current
    if current is None or _comparable(value) < _comparable(current):
        return value
    return current


def _max_dt(current: datetime | None, candidate: Any) -> datetime | None:
    value = _as_datetime(candidate)
    if value is None:
        return current
    if current is None or _comparable(value) > _comparable(current):
        return value
    return current
