"""UpdatePlan use case.

A price change only affects *future* purchases: generated vouchers carry their
own snapshot of the technical limits and never read the plan again.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.plans.application.dto import PlanDTO
from app.plans.domain.exceptions import PlanNotFound
from app.plans.domain.repositories.plan_repository import PlanRepository


@dataclass(frozen=True, slots=True)
class UpdatePlanCommand:
    plan_id: int
    name: str | None = None
    price_minor: int | None = None
    billing_cycle: str | None = None
    duration: int | None = None
    upload_speed_mbps: int | None = None
    download_speed_mbps: int | None = None
    max_devices: int | None = None
    currency: str | None = None
    is_active: bool | None = None


class UpdatePlanHandler:
    """Apply a partial update to an existing plan."""

    def __init__(self, repository: PlanRepository) -> None:
        self._repository = repository

    def handle(self, command: UpdatePlanCommand) -> PlanDTO:
        plan = self._repository.get(command.plan_id)
        if plan is None:
            raise PlanNotFound()

        changes: dict[str, object] = {
            field: value
            for field, value in (
                ("name", command.name),
                ("price_minor", command.price_minor),
                ("billing_cycle", command.billing_cycle),
                ("duration", command.duration),
                ("upload_speed_mbps", command.upload_speed_mbps),
                ("download_speed_mbps", command.download_speed_mbps),
                ("max_devices", command.max_devices),
                ("currency", command.currency),
            )
            if value is not None
        }
        # `False` is a meaningful value, so it cannot use the filter above.
        if command.is_active is not None:
            changes["is_active"] = command.is_active

        updated = plan.change(**changes) if changes else plan
        return PlanDTO.from_entity(self._repository.update(updated))
