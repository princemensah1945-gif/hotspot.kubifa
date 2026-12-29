"""CreatePlan use case."""

from __future__ import annotations

from dataclasses import dataclass

from app.branches.domain.exceptions import BranchInactive, BranchNotFound
from app.branches.domain.repositories.branch_repository import BranchRepository
from app.plans.application.dto import PlanDTO
from app.plans.domain.entities.plan import Plan
from app.plans.domain.repositories.plan_repository import PlanRepository
from app.plans.domain.services.capacity import ensure_plan_fits_branch


@dataclass(frozen=True, slots=True)
class CreatePlanCommand:
    branch_id: int
    name: str
    price_minor: int
    billing_cycle: str
    duration: int
    upload_speed_mbps: float
    download_speed_mbps: float
    max_devices: int = 1
    currency: str = "GHS"
    is_active: bool = True
    plan_type: str = "PAID"
    after_trial_policy: str = "CUT_OFF"
    trial_daily_cap: int = 50
    trial_cooldown_hours: int = 24
    idle_timeout_minutes: int | None = None
    data_limit_gb: float | None = None
    burst_enabled: bool = False
    burst_multiplier: int | None = None
    burst_upload_mbps: float | None = None
    burst_download_mbps: float | None = None
    burst_threshold_upload_mbps: float | None = None
    burst_threshold_download_mbps: float | None = None
    burst_time_seconds: int | None = None
    fup_enabled: bool = False
    fup_trigger_gb: int | None = None
    fup_reduced_upload_mbps: float | None = None
    fup_reduced_download_mbps: float | None = None
    expiry_days: int = 30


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
            expiry_days=command.expiry_days,
            upload_speed_mbps=command.upload_speed_mbps,
            download_speed_mbps=command.download_speed_mbps,
            max_devices=command.max_devices,
            currency=command.currency,
            is_active=command.is_active,
            plan_type=command.plan_type,
            after_trial_policy=command.after_trial_policy,
            trial_daily_cap=command.trial_daily_cap,
            trial_cooldown_hours=command.trial_cooldown_hours,
            idle_timeout_minutes=command.idle_timeout_minutes,
            data_limit_gb=command.data_limit_gb,
            burst_enabled=command.burst_enabled,
            burst_multiplier=command.burst_multiplier,
            burst_upload_mbps=command.burst_upload_mbps,
            burst_download_mbps=command.burst_download_mbps,
            burst_threshold_upload_mbps=command.burst_threshold_upload_mbps,
            burst_threshold_download_mbps=command.burst_threshold_download_mbps,
            burst_time_seconds=command.burst_time_seconds,
            fup_enabled=command.fup_enabled,
            fup_trigger_gb=command.fup_trigger_gb,
            fup_reduced_upload_mbps=command.fup_reduced_upload_mbps,
            fup_reduced_download_mbps=command.fup_reduced_download_mbps,
        )
        ensure_plan_fits_branch(plan, branch)
        return PlanDTO.from_entity(self._repository.add(plan))
