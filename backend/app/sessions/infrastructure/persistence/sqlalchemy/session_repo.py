"""SQLAlchemy implementation of `SessionRepository`.

Only two concerns are database-backed: resolving a MAC to its voucher/plan and
deleting the FreeRADIUS credentials during a reset. Live session data itself is
read from the routers.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import bindparam, delete, func, or_, select, text
from sqlalchemy.orm import Session

from app.sessions.domain.entities.live_session import normalise_mac
from app.sessions.domain.repositories.session_repository import (
    SessionRepository,
    VoucherLookup,
)
from app.sessions.infrastructure.persistence.sqlalchemy.models import (
    plans,
    vouchers,
)
from app.vouchers.infrastructure.persistence.sqlalchemy.models import (
    RadCheckModel,
    RadReplyModel,
    RadUserGroupModel,
    VoucherDeviceBindingModel,
)


class SqlAlchemySessionRepository(SessionRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    def find_voucher_by_mac(self, mac: str) -> VoucherLookup | None:
        canonical = normalise_mac(mac)
        if canonical is None:
            return None
        return self._lookup({canonical}).get(canonical)

    def find_vouchers_by_macs(
        self, macs: Sequence[str]
    ) -> dict[str, VoucherLookup]:
        canonical = {m for m in (normalise_mac(mac) for mac in macs) if m}
        if not canonical:
            return {}
        return self._lookup(canonical)

    def delete_radius_credentials(self, username: str) -> int:
        if not username:
            return 0
        deleted = 0
        for model in (RadCheckModel, RadReplyModel, RadUserGroupModel):
            result = self._session.execute(
                delete(model).where(model.username == username)
            )
            deleted += int(result.rowcount or 0)
        return deleted

    # ---------------------------------------------------------------- helper --
    def _lookup(self, macs: set[str]) -> dict[str, VoucherLookup]:
        binding_rows = self._session.execute(
            select(
                VoucherDeviceBindingModel.voucher_id,
                VoucherDeviceBindingModel.mac_address,
            )
            .where(
                VoucherDeviceBindingModel.state == "ACTIVE",
                func.upper(VoucherDeviceBindingModel.mac_address).in_(macs),
            )
            .order_by(
                VoucherDeviceBindingModel.bound_at.desc(),
                VoucherDeviceBindingModel.id.desc(),
            )
        ).all()
        binding_by_mac: dict[str, int] = {}
        for row in binding_rows:
            mac = normalise_mac(row.mac_address)
            if mac and mac not in binding_by_mac:
                binding_by_mac[mac] = int(row.voucher_id)
        bound_voucher_ids = sorted(set(binding_by_mac.values()))

        conditions = [func.upper(vouchers.c.mac_address).in_(macs)]
        if bound_voucher_ids:
            conditions.append(vouchers.c.id.in_(bound_voucher_ids))
        statement = (
            select(
                vouchers.c.id,
                vouchers.c.code,
                vouchers.c.hidden_username,
                vouchers.c.radius_username,
                vouchers.c.plan_id,
                vouchers.c.mac_address,
                vouchers.c.status,
                vouchers.c.used_at,
                vouchers.c.expires_at,
                vouchers.c.duration,
                vouchers.c.billing_cycle,
                vouchers.c.expiry_days,
                vouchers.c.data_limit_gb,
                vouchers.c.fup_enabled,
                vouchers.c.fup_throttled_at,
                plans.c.name,
            )
            .select_from(
                vouchers.outerjoin(plans, plans.c.id == vouchers.c.plan_id)
            )
            .where(or_(*conditions))
            .order_by(vouchers.c.used_at.desc())
        )
        rows = self._session.execute(statement).all()
        rows_by_id = {int(row.id): row for row in rows}

        # Legacy vouchers can hold different values in `radius_username` and
        # `hidden_username`; accounting rows may sit under either, so query
        # both (the same pair the customer status query uses).
        usernames_by_voucher: dict[int, set[str]] = {}
        all_usernames: set[str] = set()
        for row in rows:
            names = {
                str(value)
                for value in (row.radius_username, row.hidden_username)
                if value
            }
            usernames_by_voucher[int(row.id)] = names
            all_usernames |= names

        used_by_username: dict[str, tuple[int, int, int]] = {}
        open_by_user_mac: dict[tuple[str, str], tuple[int, int]] = {}
        if all_usernames:
            used_rows = self._session.execute(
                text(
                    """
                    SELECT username,
                           COALESCE(SUM(acctsessiontime), 0) AS used_seconds,
                           COALESCE(SUM(acctinputoctets), 0) AS used_bytes_in,
                           COALESCE(SUM(acctoutputoctets), 0) AS used_bytes_out
                      FROM radacct
                     WHERE username IN :usernames
                       AND acctstoptime IS NOT NULL
                     GROUP BY username
                    """
                ).bindparams(bindparam("usernames", expanding=True)),
                {"usernames": sorted(all_usernames)},
            ).all()
            used_by_username = {
                str(row.username): (
                    int(row.used_seconds or 0),
                    int(row.used_bytes_in or 0),
                    int(row.used_bytes_out or 0),
                )
                for row in used_rows
            }
            open_rows = self._session.execute(
                text(
                    """
                    SELECT username,
                           callingstationid,
                           COALESCE(SUM(acctinputoctets), 0) AS open_bytes_in,
                           COALESCE(SUM(acctoutputoctets), 0) AS open_bytes_out
                      FROM radacct
                     WHERE username IN :usernames
                       AND acctstoptime IS NULL
                     GROUP BY username, callingstationid
                    """
                ).bindparams(bindparam("usernames", expanding=True)),
                {"usernames": sorted(all_usernames)},
            ).all()
            for open_row in open_rows:
                key = (
                    str(open_row.username),
                    normalise_mac(open_row.callingstationid) or "",
                )
                prev_in, prev_out = open_by_user_mac.get(key, (0, 0))
                open_by_user_mac[key] = (
                    prev_in + int(open_row.open_bytes_in or 0),
                    prev_out + int(open_row.open_bytes_out or 0),
                )

        def _open_totals_for(voucher_id: int, mac: str) -> tuple[int, int]:
            names = usernames_by_voucher.get(voucher_id, set())
            canonical = normalise_mac(mac) or ""
            total_in = 0
            total_out = 0
            for name in names:
                for row_mac in (canonical, ""):
                    value = open_by_user_mac.get((name, row_mac))
                    if value is None:
                        continue
                    total_in += value[0]
                    total_out += value[1]
            return total_in, total_out

        def build_lookup(row, mac: str) -> VoucherLookup:
            voucher_id = int(row.id)
            names = usernames_by_voucher.get(voucher_id, set())
            used_seconds = 0
            used_in = 0
            used_out = 0
            for name in names:
                seconds, bytes_in, bytes_out = used_by_username.get(
                    name, (0, 0, 0)
                )
                used_seconds += seconds
                used_in += bytes_in
                used_out += bytes_out
            open_in, open_out = _open_totals_for(voucher_id, mac)
            return VoucherLookup(
                voucher_id=voucher_id,
                code=str(row.code),
                hidden_username=str(row.hidden_username),
                plan_id=int(row.plan_id),
                plan_name=str(row.name) if row.name is not None else None,
                mac_address=mac,
                status=str(row.status),
                used_at=row.used_at,
                expires_at=row.expires_at,
                duration=(
                    int(row.duration) if row.duration is not None else None
                ),
                billing_cycle=(
                    str(row.billing_cycle)
                    if row.billing_cycle is not None
                    else None
                ),
                expiry_days=(
                    int(row.expiry_days)
                    if row.expiry_days is not None
                    else None
                ),
                used_seconds=used_seconds,
                used_bytes_in=used_in,
                used_bytes_out=used_out,
                open_bytes_in=open_in,
                open_bytes_out=open_out,
                data_limit_gb=(
                    float(row.data_limit_gb)
                    if row.data_limit_gb is not None
                    else None
                ),
                fup_enabled=bool(row.fup_enabled),
                fup_throttled_at=row.fup_throttled_at,
            )

        lookups: dict[str, VoucherLookup] = {}
        for mac, voucher_id in binding_by_mac.items():
            row = rows_by_id.get(voucher_id)
            if row is not None:
                lookups[mac] = build_lookup(row, mac)

        binding_macs_by_voucher: dict[int, set[str]] = {}
        for mac, voucher_id in binding_by_mac.items():
            binding_macs_by_voucher.setdefault(voucher_id, set()).add(mac)

        for row in rows:
            legacy_mac = normalise_mac(row.mac_address)
            if legacy_mac is None or legacy_mac in lookups:
                continue
            voucher_id = int(row.id)
            voucher_binding_macs = binding_macs_by_voucher.get(voucher_id)
            if voucher_binding_macs and legacy_mac not in voucher_binding_macs:
                # Active bindings are authoritative; do not resurrect a stale
                # legacy alias once other bindings exist.
                continue
            lookups[legacy_mac] = build_lookup(row, legacy_mac)

        # Preserve the most-recent-voucher-matches-MAC semantics for legacy
        # rows when multiple vouchers share the same MAC alias.
        return lookups
