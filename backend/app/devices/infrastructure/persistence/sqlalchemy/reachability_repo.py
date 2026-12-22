"""SQLAlchemy implementation of `ReachabilityRepository`.

This adapter deliberately uses its **own** session (`session_scope`): a failing
live read raises a 502, which makes the request session roll back. The status
update has to survive that rollback, so it commits independently.

A device an admin disabled (`INACTIVE`) is never flipped by reachability - that
state is a deliberate decision, not a measurement.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import update

from app.devices.domain.entities.device import ACTIVE, INACTIVE, UNREACHABLE
from app.devices.domain.repositories.reachability_repository import (
    ReachabilityRepository,
)
from app.devices.infrastructure.persistence.sqlalchemy.models import DeviceModel
from app.shared.persistence.base import session_scope
from app.shared.clock import utcnow


class SqlAlchemyReachabilityRepository(ReachabilityRepository):
    def mark_reachable(
        self,
        device_id: int,
        at: datetime | None = None,
        latency_ms: int | None = None,
    ) -> None:
        self._record(device_id, ACTIVE, at or utcnow(), latency_ms=latency_ms)

    def mark_unreachable(self, device_id: int, at: datetime | None = None) -> None:
        self._record(device_id, UNREACHABLE, at or utcnow())

    # ---------------------------------------------------------------- helper --
    @staticmethod
    def _record(
        device_id: int,
        status: str,
        at: datetime,
        *,
        latency_ms: int | None = None,
    ) -> None:
        values: dict[str, object] = {"status": status, "last_check": at}
        if latency_ms is not None:
            values["latency_ms"] = max(0, int(latency_ms))
        with session_scope() as session:
            session.execute(
                update(DeviceModel)
                .where(
                    DeviceModel.id == device_id,
                    DeviceModel.status != INACTIVE,
                )
                .values(**values)
            )
