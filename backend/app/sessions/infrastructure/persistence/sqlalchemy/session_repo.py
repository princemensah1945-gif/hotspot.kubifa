"""SQLAlchemy implementation of `SessionRepository`.

Only two concerns are database-backed: resolving a MAC to its voucher/plan and
deleting the FreeRADIUS credentials during a reset. Live session data itself is
read from the routers.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.sessions.application.usage.voucher_usage_service import (
    VoucherUsageService,
)
from app.sessions.domain.entities.live_session import normalise_mac
from app.sessions.domain.entities.voucher_usage import VoucherUsageSnapshot
from app.sessions.domain.repositories.session_repository import (
    SessionRepository,
    VoucherLookup,
)
from app.sessions.domain.services.usage import split_open_usage
from app.sessions.infrastructure.persistence.sqlalchemy.voucher_usage_repo import (
    SqlAlchemyVoucherUsageRepository,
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

        # One canonical snapshot per voucher: resolves every RADIUS username
        # form once and serves both admin Live Sessions and the customer
        # `/status` handler so the two can never drift.
        usage_service = VoucherUsageService(
            SqlAlchemyVoucherUsageRepository(session=self._session)
        )
        snapshots = usage_service.snapshots(sorted(rows_by_id))

        def build_lookup(row, mac: str) -> VoucherLookup:
            voucher_id = int(row.id)
            snapshot: VoucherUsageSnapshot | None = snapshots.get(
                voucher_id
            )
            current_open, _other_open = (
                split_open_usage(snapshot, mac)
                if snapshot is not None
                else (None, None)
            )
            closed = snapshot.closed if snapshot is not None else None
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
                used_seconds=max(0, int(closed.seconds or 0))
                if closed is not None
                else 0,
                used_bytes_in=max(0, int(closed.bytes_in or 0))
                if closed is not None
                else 0,
                used_bytes_out=max(0, int(closed.bytes_out or 0))
                if closed is not None
                else 0,
                open_bytes_in=(
                    max(0, int(current_open.bytes_in or 0))
                    if current_open is not None
                    else 0
                ),
                open_bytes_out=(
                    max(0, int(current_open.bytes_out or 0))
                    if current_open is not None
                    else 0
                ),
                usage_snapshot=snapshot,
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
