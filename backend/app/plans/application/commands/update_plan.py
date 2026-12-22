"""UpdatePlan use case.

A price change only affects *future* purchases: generated vouchers carry their
own snapshot of the technical limits and never read the plan again.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.branches.domain.repositories.branch_repository import BranchRepository
from app.plans.application.dto import PlanDTO
from app.plans.domain.exceptions import PlanNotFound
from app.plans.domain.repositories.plan_repository import PlanRepository
from app.plans.domain.services.capacity import ensure_plan_fits_branch

_UNSET: Any = object()

_NULLABLE_FIELDS = frozenset(
    {
        "idle_timeout_minutes",
        "data_limit_gb",
        "burst_multiplier",
        "burst_upload_mbps",
        "burst_download_mbps",
        "burst_threshold_upload_mbps",
        "burst_threshold_download_mbps",
        "burst_time_seconds",
        "fup_trigger_gb",
        "fup_reduced_upload_mbps",
        "fup_reduced_download_mbps",
    }
)

_UPDATABLE_FIELDS = (
    "name",
    "price_minor",
    "billing_cycle",
    "duration",
    "expiry_days",
    "upload_speed_mbps",
    "download_speed_mbps",
    "max_devices",
    "currency",
    "is_active",
    "plan_type",
    "after_trial_policy",
    "trial_daily_cap",
    "trial_cooldown_hours",
    "idle_timeout_minutes",
    "data_limit_gb",
    "burst_enabled",
    "burst_multiplier",
    "burst_upload_mbps",
    "burst_download_mbps",
    "burst_threshold_upload_mbps",
    "burst_threshold_download_mbps",
    "burst_time_seconds",
    "fup_enabled",
    "fup_trigger_gb",
    "fup_reduced_upload_mbps",
    "fup_reduced_download_mbps",
)


@dataclass(frozen=True, slots=True)
class UpdatePlanCommand:
    plan_id: int
    name: Any = _UNSET
    price_minor: Any = _UNSET
    billing_cycle: Any = _UNSET
    duration: Any = _UNSET
    expiry_days: Any = _UNSET
    upload_speed_mbps: Any = _UNSET
    download_speed_mbps: Any = _UNSET
    max_devices: Any = _UNSET
    currency: Any = _UNSET
    is_active: Any = _UNSET
    plan_type: Any = _UNSET
    after_trial_policy: Any = _UNSET
    trial_daily_cap: Any = _UNSET
    trial_cooldown_hours: Any = _UNSET
    idle_timeout_minutes: Any = _UNSET
    data_limit_gb: Any = _UNSET
    burst_enabled: Any = _UNSET
    burst_multiplier: Any = _UNSET
    burst_upload_mbps: Any = _UNSET
    burst_download_mbps: Any = _UNSET
    burst_threshold_upload_mbps: Any = _UNSET
    burst_threshold_download_mbps: Any = _UNSET
    burst_time_seconds: Any = _UNSET
    fup_enabled: Any = _UNSET
    fup_trigger_gb: Any = _UNSET
    fup_reduced_upload_mbps: Any = _UNSET
    fup_reduced_download_mbps: Any = _UNSET


class UpdatePlanHandler:
    """Apply a partial update to an existing plan."""

    def __init__(
        self,
        repository: PlanRepository,
        branches: BranchRepository | None = None,
    ) -> None:
        self._repository = repository
        self._branches = branches

    def handle(self, command: UpdatePlanCommand) -> PlanDTO:
        plan = self._repository.get(command.plan_id)
        if plan is None:
            raise PlanNotFound()

        changes: dict[str, object] = {}
        for field in _UPDATABLE_FIELDS:
            value = getattr(command, field)
            if value is _UNSET:
                continue
            # Preserve the old semantics for non-nullable fields: `null` is
            # treated as omitted, while nullable limits can be explicitly
            # cleared (e.g. unlimited data or disabled FUP).
            if value is None and field not in _NULLABLE_FIELDS:
                continue
            changes[field] = value

        updated = plan.change(**changes) if changes else plan
        if self._branches is not None:
            branch = self._branches.get(updated.branch_id)
            if branch is not None:
                ensure_plan_fits_branch(updated, branch)
        return PlanDTO.from_entity(self._repository.update(updated))
