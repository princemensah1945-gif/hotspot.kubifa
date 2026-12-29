"""Record voucher redemption attempts and name their failure reasons.

Recording is best-effort: an audit insert must never break a redemption or a
payment webhook, so write failures are logged and swallowed.
"""

from __future__ import annotations

import logging
from datetime import datetime

from app.plans.domain.entities.plan import Plan
from app.shared.clock import utcnow
from app.vouchers.domain.entities.voucher_transaction import (
    REASON_ERROR,
    REASON_EXPIRED,
    REASON_INVALID_CODE,
    REASON_IN_USE,
    REASON_LOCKED,
    REASON_MAC_MISMATCH,
    REASON_NOT_FOUND,
    REASON_DEVICE_NOT_VERIFIED,
    REASON_PROVISIONING_FAILED,
    REASON_ROUTER_UNREACHABLE,
    REASON_SWITCH_CONFLICT,
    REASON_SWITCH_COOLDOWN,
    REASON_SWITCH_REQUIRED,
    REASON_SWITCH_SECRET_INVALID,
    REASON_SWITCH_SECRET_LOCKED,
    REASON_TRIAL_CLAIMED,
    REASON_TRIAL_NOT_SWITCHABLE,
    REASON_VOID,
    VoucherTransaction,
)
from app.vouchers.domain.exceptions import (
    InvalidMacAddress,
    ProvisioningFailed,
    TrialAlreadyClaimed,
    VoucherCodeInvalid,
    VoucherDeviceNotVerified,
    VoucherExpired,
    VoucherInUse,
    VoucherLocked,
    VoucherMacMismatch,
    VoucherNotFound,
    VoucherRouterUnavailable,
    VoucherSwitchConflict,
    VoucherSwitchCooldown,
    VoucherSwitchRequired,
    VoucherSwitchSecretInvalid,
    VoucherSwitchSecretLocked,
    VoucherSwitchSecretRequired,
    VoucherTrialNotSwitchable,
    VoucherVoided,
)
from app.vouchers.domain.repositories.voucher_transaction_repository import (
    VoucherTransactionRepository,
)

logger = logging.getLogger(__name__)


def failure_reason(error: Exception) -> str:
    """Map a domain error onto the short reason stored in the audit row."""
    if isinstance(error, VoucherExpired):
        return REASON_EXPIRED
    if isinstance(error, VoucherSwitchRequired):
        return REASON_SWITCH_REQUIRED
    if isinstance(error, VoucherSwitchSecretLocked):
        return REASON_SWITCH_SECRET_LOCKED
    if isinstance(error, (VoucherSwitchSecretRequired, VoucherSwitchSecretInvalid)):
        return REASON_SWITCH_SECRET_INVALID
    if isinstance(error, VoucherSwitchCooldown):
        return REASON_SWITCH_COOLDOWN
    if isinstance(error, VoucherDeviceNotVerified):
        return REASON_DEVICE_NOT_VERIFIED
    if isinstance(error, VoucherRouterUnavailable):
        return REASON_ROUTER_UNREACHABLE
    if isinstance(error, VoucherSwitchConflict):
        return REASON_SWITCH_CONFLICT
    if isinstance(error, VoucherTrialNotSwitchable):
        return REASON_TRIAL_NOT_SWITCHABLE
    if isinstance(error, VoucherInUse):
        return REASON_IN_USE
    if isinstance(error, VoucherMacMismatch):
        return REASON_MAC_MISMATCH
    if isinstance(error, VoucherVoided):
        return REASON_VOID
    if isinstance(error, VoucherNotFound):
        return REASON_NOT_FOUND
    if isinstance(error, VoucherLocked):
        return REASON_LOCKED
    if isinstance(error, (VoucherCodeInvalid, InvalidMacAddress)):
        return REASON_INVALID_CODE
    if isinstance(error, ProvisioningFailed):
        return REASON_PROVISIONING_FAILED
    if isinstance(error, TrialAlreadyClaimed):
        return REASON_TRIAL_CLAIMED
    return REASON_ERROR


def record_attempt(
    repository: VoucherTransactionRepository,
    *,
    code: str,
    channel: str,
    result: str,
    mac_address: str | None,
    voucher_id: int | None = None,
    branch_id: int | None = None,
    plan_id: int | None = None,
    plan: Plan | None = None,
    failure_reason: str | None = None,
    payment_ref: str | None = None,
    amount_minor: int | None = None,
    now: datetime | None = None,
) -> VoucherTransaction | None:
    """Insert one attempt row; returns None when the write failed."""
    code = str(code)
    if amount_minor is None:
        amount_minor = plan.price_minor if plan is not None else 0
    try:
        return repository.add(
            VoucherTransaction(
                id=None,
                code=code[:32],
                channel=channel,
                result=result,
                occurred_at=now or utcnow(),
                amount_minor=amount_minor,
                currency=plan.currency if plan is not None else "GHS",
                voucher_id=voucher_id if voucher_id is not None else None,
                branch_id=(
                    branch_id
                    if branch_id is not None
                    else plan.branch_id if plan is not None else None
                ),
                plan_id=(
                    plan_id
                    if plan_id is not None
                    else plan.id if plan is not None else None
                ),
                plan_name=plan.name if plan is not None else None,
                mac_address=mac_address,
                payment_ref=payment_ref,
                failure_reason=failure_reason,
            )
        )
    except Exception:  # noqa: BLE001 - auditing must never break the flow
        logger.exception("Could not record voucher attempt for %s", code[:8])
        return None
