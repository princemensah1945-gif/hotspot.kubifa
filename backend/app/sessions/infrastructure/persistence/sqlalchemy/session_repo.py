"""SQLAlchemy implementation of `SessionRepository`.

Only two concerns are database-backed: resolving a MAC to its voucher/plan and
deleting the FreeRADIUS credentials during a reset. Live session data itself is
read from the routers.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import delete, func, select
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
        statement = (
            select(
                vouchers.c.id,
                vouchers.c.code,
                vouchers.c.hidden_username,
                vouchers.c.plan_id,
                vouchers.c.mac_address,
                vouchers.c.status,
                vouchers.c.used_at,
                vouchers.c.expires_at,
                plans.c.name,
            )
            .select_from(
                vouchers.outerjoin(plans, plans.c.id == vouchers.c.plan_id)
            )
            .where(func.upper(vouchers.c.mac_address).in_(macs))
            .order_by(vouchers.c.used_at.desc())
        )
        rows = self._session.execute(statement).all()

        lookups: dict[str, VoucherLookup] = {}
        for row in rows:
            mac = normalise_mac(row.mac_address)
            if mac is None or mac in lookups:
                # Keep the most recently used voucher per MAC.
                continue
            lookups[mac] = VoucherLookup(
                voucher_id=int(row.id),
                code=str(row.code),
                hidden_username=str(row.hidden_username),
                plan_id=int(row.plan_id),
                plan_name=str(row.name) if row.name is not None else None,
                mac_address=mac,
                status=str(row.status),
                used_at=row.used_at,
                expires_at=row.expires_at,
            )
        return lookups
