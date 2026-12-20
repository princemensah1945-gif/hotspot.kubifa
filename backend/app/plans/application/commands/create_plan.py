"""CreatePlan use case."""

from __future__ import annotations

from dataclasses import dataclass

from app.branches.domain.exceptions import BranchInactive, BranchNotFound
from app.branches.domain.repositories.branch_repository import BranchRepository
from app.plans.application.dto import PlanDTO
from app.plans.domain.entities.plan import Plan
from app.plans.domain.repositories.plan_repository import PlanRepository


@dataclass(frozen=True, slots=True)
class CreatePlanCommand:
    branch_id: int
    name: str
    price_minor: int
    billing_cycle: str
    duration: int
    upload_speed_mbps: int
    download_speed_mbps: int
    max_devices: int = 1
    currency: str = "GHS"
    is_active: bool = True


class CreatePlanHandler:
    """Create a plan. Validation lives in the entity, not in the router."""

    def __init__(
        self, repository: PlanRepository, branches: BranchRepository
    ) -> None:
        self._repository = repository
        self._branches = branches

    def handle(self, command: CreatePlanCommand) -> PlanDTO:
        branch = self._branches.get(command.branch_id)
        if branch is None:
            raise BranchNotFound()
        if not branch.is_active:
            raise BranchInactive()

        plan = Plan(
            id=None,
            branch_id=command.branch_id,
            name=command.name,
            price_minor=command.price_minor,
            billing_cycle=command.billing_cycle,
            duration=command.duration,
            upload_speed_mbps=command.upload_speed_mbps,
            download_speed_mbps=command.download_speed_mbps,
            max_devices=command.max_devices,
            currency=command.currency,
            is_active=command.is_active,
        )
        return PlanDTO.from_entity(self._repository.add(plan))
