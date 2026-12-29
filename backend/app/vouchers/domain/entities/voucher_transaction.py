"""Voucher redemption attempts (successful and failed).

One row per attempt, written by every redemption path:

  * `ONLINE` - the voucher was auto-redeemed after a successful ExpressPay
    payment (linked to the ledger row through `payment_ref`);
  * `MANUAL` - a customer typed the code, or a printed voucher was redeemed.

Money rules (enforced by the Finance queries, not here):
  * revenue = `transactions(SUCCESS)` + `voucher_transactions(SUCCESS,
    channel=MANUAL)` - the ONLINE rows are the fulfilment of a payment that is
    already counted, so adding them would double count;
  * `FAILED` rows are displayed but never add revenue;
  * `ALREADY_ACTIVE` marks a same-device re-entry: visible, never a new sale.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

CHANNEL_ONLINE = "ONLINE"
CHANNEL_MANUAL = "MANUAL"
CHANNELS: frozenset[str] = frozenset({CHANNEL_ONLINE, CHANNEL_MANUAL})

RESULT_SUCCESS = "SUCCESS"
RESULT_FAILED = "FAILED"
RESULT_ALREADY_ACTIVE = "ALREADY_ACTIVE"
RESULT_SWITCHED = "SWITCHED"
RESULTS: frozenset[str] = frozenset(
    {RESULT_SUCCESS, RESULT_FAILED, RESULT_ALREADY_ACTIVE, RESULT_SWITCHED}
)

REASON_EXPIRED = "EXPIRED"
REASON_IN_USE = "IN_USE"
REASON_MAC_MISMATCH = "MAC_MISMATCH"
REASON_VOID = "VOID"
REASON_NOT_FOUND = "NOT_FOUND"
REASON_LOCKED = "LOCKED"
REASON_INVALID_CODE = "INVALID_CODE"
REASON_WRONG_BRANCH = "WRONG_BRANCH"
REASON_PROVISIONING_FAILED = "PROVISIONING_FAILED"
REASON_TRIAL_CLAIMED = "TRIAL_CLAIMED"
REASON_SWITCH_REQUIRED = "SWITCH_REQUIRED"
REASON_SWITCH_COOLDOWN = "SWITCH_COOLDOWN"
REASON_DEVICE_NOT_VERIFIED = "DEVICE_NOT_VERIFIED"
REASON_ROUTER_UNREACHABLE = "ROUTER_UNREACHABLE"
REASON_SWITCH_CONFLICT = "SWITCH_CONFLICT"
REASON_SWITCH_SECRET_INVALID = "SWITCH_SECRET_INVALID"
REASON_SWITCH_SECRET_LOCKED = "SWITCH_SECRET_LOCKED"
REASON_TRIAL_NOT_SWITCHABLE = "TRIAL_NOT_SWITCHABLE"
REASON_ERROR = "ERROR"


@dataclass(slots=True)
class VoucherTransaction:
    """Immutable-ish audit row for one redemption attempt."""

    id: int | None
    code: str
    channel: str
    result: str
    occurred_at: datetime
    # Snapshots: the plan may be renamed, repriced or deleted later.
    amount_minor: int = 0
    currency: str = "GHS"
    voucher_id: int | None = None
    branch_id: int | None = None
    plan_id: int | None = None
    plan_name: str | None = None
    mac_address: str | None = None
    payment_ref: str | None = None
    failure_reason: str | None = None
    created_at: datetime | None = None
