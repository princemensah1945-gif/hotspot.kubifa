"""Application DTOs for the Plans context."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.plans.domain.entities.plan import Plan


@dataclass(frozen=True, slots=True)
class PlanDTO:
    id: int
    branch_id: int
    name: str
    price_minor: int
    currency: str
    billing_cycle: str
    duration: int
    expiry_days: int
    upload_speed_mbps: float
    download_speed_mbps: float
    max_devices: int
    is_active: bool
    plan_type: str
    after_trial_policy: str
    trial_daily_cap: int
    trial_cooldown_hours: int
    idle_timeout_minutes: int | None
    data_limit_gb: float | None
    burst_enabled: bool
    burst_multiplier: int | None
    burst_upload_mbps: float | None
    burst_download_mbps: float | None
    burst_threshold_upload_mbps: float | None
    burst_threshold_download_mbps: float | None
    burst_time_seconds: int | None
    fup_enabled: bool
    fup_trigger_gb: int | None
    fup_reduced_upload_mbps: float | None
    fup_reduced_download_mbps: float | None
    created_at: datetime | None
    updated_at: datetime | None

    @classmethod
    def from_entity(cls, plan: Plan) -> "PlanDTO":
        if plan.id is None:
            raise ValueError("Plan must be persisted before it can be returned.")
        return cls(
            id=plan.id,
            branch_id=plan.branch_id,
            name=plan.name,
            price_minor=plan.price_minor,
            currency=plan.currency,
            billing_cycle=plan.billing_cycle.value,
            duration=plan.duration,
            expiry_days=plan.expiry_days,
            upload_speed_mbps=plan.upload_speed_mbps,
            download_speed_mbps=plan.download_speed_mbps,
            max_devices=plan.max_devices,
            is_active=plan.is_active,
            plan_type=plan.plan_type.value,
            after_trial_policy=plan.after_trial_policy.value,
            trial_daily_cap=plan.trial_daily_cap,
            trial_cooldown_hours=plan.trial_cooldown_hours,
            idle_timeout_minutes=plan.idle_timeout_minutes,
            data_limit_gb=plan.data_limit_gb,
            burst_enabled=plan.burst_enabled,
            burst_multiplier=plan.burst_multiplier,
            burst_upload_mbps=plan.burst_upload_mbps,
            burst_download_mbps=plan.burst_download_mbps,
            burst_threshold_upload_mbps=plan.burst_threshold_upload_mbps,
            burst_threshold_download_mbps=plan.burst_threshold_download_mbps,
            burst_time_seconds=plan.burst_time_seconds,
            fup_enabled=plan.fup_enabled,
            fup_trigger_gb=plan.fup_trigger_gb,
            fup_reduced_upload_mbps=plan.fup_reduced_upload_mbps,
            fup_reduced_download_mbps=plan.fup_reduced_download_mbps,
            created_at=plan.created_at,
            updated_at=plan.updated_at,
        )


@dataclass(frozen=True, slots=True)
class PlanSummaryDTO:
    total: int
    active: int
    inactive: int


@dataclass(frozen=True, slots=True)
class PlanPage:
    items: list[PlanDTO]
    total: int
    page: int
    page_size: int
    summary: PlanSummaryDTO
