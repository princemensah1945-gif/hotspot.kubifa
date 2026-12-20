"""Expected failures raised by the Branches context."""

from __future__ import annotations

from app.shared.exceptions import AppError


class BranchError(AppError):
    code = "branch_error"
    http_status = 400
    default_message = "Branch request could not be processed."


class InvalidBranch(BranchError):
    code = "invalid_branch"
    default_message = "The branch definition is invalid."


class BranchNotFound(BranchError):
    code = "branch_not_found"
    http_status = 404
    default_message = "Branch not found."


class BranchInactive(BranchError):
    code = "branch_inactive"
    http_status = 409
    default_message = "This branch is inactive."


class BranchAlreadyExists(BranchError):
    code = "branch_name_taken"
    http_status = 409
    default_message = "A branch with this name already exists."


class BranchInUse(BranchError):
    code = "branch_in_use"
    http_status = 409
    default_message = "This branch still has plans or vouchers; disable it instead."
