"""One definition of the daily free-trial cap, shared by every surface.

The Dashboard card, the Branch Management table and the claim endpoint must
agree, so they all read the same numbers from here:

* the window is a **local calendar day** (`local_day_window(APP_TIMEZONE)`,
  converted to naive UTC by the caller);
* only **ACTIVE** `FREE_TRIAL` plans count - a disabled trial plan contributes
  neither its `trial_daily_cap` (denominator) nor its claims (numerator);
* claims are counted per ``(plan_id, branch_id)`` bucket, exactly like the
  enforcement in `public_voucher_router._enforce_trial_cap` /
  `voucher_repo.count_trial_claims_between`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.plans.infrastructure.persistence.sqlalchemy.models import PlanModel
from app.vouchers.infrastructure.persistence.sqlalchemy.models import (
    TrialClaimModel,
)

_FREE_TRIAL = "FREE_TRIAL"


@dataclass(frozen=True, slots=True)
class TrialCapBucket:
    """Today's free-trial usage of one branch."""

    branch_id: int
    #: True when the branch has at least one ACTIVE FREE_TRIAL plan.
    active: bool
    #: Sum of `trial_daily_cap` over the branch's ACTIVE FREE_TRIAL plans.
    cap: int
    #: Claims inside the window on those same active plans.
    claims: int


def trial_cap_stats(
    session: Session,
    *,
    start: datetime,
    end: datetime,
    branch_ids: Iterable[int] | None = None,
) -> dict[int, TrialCapBucket]:
    """Return ``branch_id -> TrialCapBucket`` for the local-day window.

    Branches that have no FREE_TRIAL plan at all are absent from the mapping
    (callers render them as "unknown"); a branch whose trial plans are all
    inactive is present with ``active=False, cap=0, claims=0``.
    """
    filters = [PlanModel.plan_type == _FREE_TRIAL]
    if branch_ids is not None:
        ids = {int(branch_id) for branch_id in branch_ids if branch_id is not None}
        if not ids:
            return {}
        filters.append(PlanModel.branch_id.in_(ids))

    plan_rows = session.execute(
        select(
            PlanModel.id,
            PlanModel.branch_id,
            PlanModel.trial_daily_cap,
            PlanModel.is_active,
        ).where(*filters)
    ).all()
    if not plan_rows:
        return {}

    active_ids = sorted(
        {int(row.id) for row in plan_rows if bool(row.is_active)}
    )
    claims_by_bucket: dict[tuple[int, int], int] = {}
    if active_ids:
        claim_rows = session.execute(
            select(
                TrialClaimModel.plan_id,
                TrialClaimModel.branch_id,
                func.count(),
            )
            .where(
                TrialClaimModel.plan_id.in_(active_ids),
                TrialClaimModel.claimed_at >= start,
                TrialClaimModel.claimed_at < end,
            )
            .group_by(TrialClaimModel.plan_id, TrialClaimModel.branch_id)
        ).all()
        claims_by_bucket = {
            (int(plan_id), int(branch_id)): int(count)
            for plan_id, branch_id, count in claim_rows
        }

    buckets: dict[int, TrialCapBucket] = {}
    for row in plan_rows:
        branch_id = int(row.branch_id)
        bucket = buckets.get(
            branch_id,
            TrialCapBucket(branch_id=branch_id, active=False, cap=0, claims=0),
        )
        if bool(row.is_active):
            bucket = TrialCapBucket(
                branch_id=branch_id,
                active=True,
                cap=bucket.cap + int(row.trial_daily_cap or 0),
                claims=bucket.claims
                + claims_by_bucket.get((int(row.id), branch_id), 0),
            )
        buckets[branch_id] = bucket
    return buckets
