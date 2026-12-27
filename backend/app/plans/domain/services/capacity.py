"""Validate plan speeds against the branch's real backhaul capacity."""

from __future__ import annotations

from typing import Any

from app.plans.domain.entities.plan import Plan
from app.plans.domain.exceptions import PlanExceedsBranchCapacity


def ensure_plan_fits_branch(plan: Plan, branch: Any) -> None:
    """Block a plan whose configured speed exceeds the branch link."""
    branches = (
        ("upload", plan.upload_speed_mbps, getattr(branch, "upload_capacity_mbps", None)),
        ("download", plan.download_speed_mbps, getattr(branch, "download_capacity_mbps", None)),
    )
    for direction, speed, capacity in branches:
        if capacity is not None and float(speed) > float(capacity):
            raise PlanExceedsBranchCapacity(
                f"Plan {direction} speed ({speed} Mbps) exceeds branch capacity "
                f"({capacity} Mbps)."
            )
    if plan.burst_enabled:
        burst_checks = (
            ("burst upload", plan.burst_upload_mbps, getattr(branch, "upload_capacity_mbps", None)),
            ("burst download", plan.burst_download_mbps, getattr(branch, "download_capacity_mbps", None)),
        )
        for label, speed, capacity in burst_checks:
            if capacity is not None and speed is not None and float(speed) > float(capacity):
                raise PlanExceedsBranchCapacity(
                    f"Plan {label} speed ({speed} Mbps) exceeds branch capacity "
                    f"({capacity} Mbps)."
                )
