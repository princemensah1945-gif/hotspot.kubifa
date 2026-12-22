"""Expected failures raised by the Plans context."""

from __future__ import annotations

from app.shared.exceptions import AppError


class PlanError(AppError):
    """Base class for plan failures."""

    code = "plan_error"
    http_status = 400
    default_message = "Plan request could not be processed."


class InvalidPlan(PlanError):
    code = "invalid_plan"
    default_message = "The plan definition is invalid."


class PlanExceedsBranchCapacity(InvalidPlan):
    code = "plan_exceeds_branch_capacity"
    default_message = (
        "Plan speed exceeds the branch's configured backhaul capacity."
    )


class PlanNotFound(PlanError):
    code = "plan_not_found"
    http_status = 404
    default_message = "Plan not found."


class PlanInactive(PlanError):
    code = "plan_inactive"
    http_status = 409
    default_message = "This plan is disabled and cannot be sold or used for new vouchers."


class PlanInUse(PlanError):
    code = "plan_in_use"
    http_status = 409
    default_message = "This plan still has voucher batches or vouchers; disable it instead."
