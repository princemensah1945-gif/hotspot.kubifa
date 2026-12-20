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
    upload_speed_mbps: int
    download_speed_mbps: int
    max_devices: int
    is_active: bool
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
            upload_speed_mbps=plan.upload_speed_mbps,
            download_speed_mbps=plan.download_speed_mbps,
            max_devices=plan.max_devices,
            is_active=plan.is_active,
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
