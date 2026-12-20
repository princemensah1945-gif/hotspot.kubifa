"""Repository port for the Plan aggregate."""

from __future__ import annotations

from typing import Protocol

from app.plans.domain.entities.plan import Plan


class PlanRepository(Protocol):
    """Persistence port. Implementations own transaction boundaries."""

    def add(self, plan: Plan) -> Plan:
        """Persist a new plan and return it with its generated id."""
        ...

    def update(self, plan: Plan) -> Plan:
        """Persist changes to an existing plan; raises `PlanNotFound`."""
        ...

    def get(self, plan_id: int) -> Plan | None:
        """Return one plan or ``None`` when it does not exist."""
        ...

    def delete(self, plan_id: int) -> None:
        """Remove a plan; raises `PlanNotFound` / `PlanInUse`."""
        ...

    def list(
        self,
        *,
        active_only: bool,
        branch_id: int | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Plan], int]:
        """Return ``(items, total)`` for the requested page."""
        ...

    def summary(self) -> tuple[int, int]:
        """Return ``(total, active)`` across every plan."""
        ...
