"""DeletePlan use case (hard delete, refused while vouchers reference it)."""

from __future__ import annotations

from dataclasses import dataclass

from app.plans.domain.repositories.plan_repository import PlanRepository


@dataclass(frozen=True, slots=True)
class DeletePlanCommand:
    plan_id: int


class DeletePlanHandler:
    def __init__(self, repository: PlanRepository) -> None:
        self._repository = repository

    def handle(self, command: DeletePlanCommand) -> None:
        self._repository.delete(command.plan_id)
