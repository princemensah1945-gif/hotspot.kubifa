"""ProcessPaymentAllocation: ExpressPay webhook -> voucher allocation.

Thin alias module kept for the documented bounded-context layout. The
implementation lives in `process_payment_webhook.py`, which already performs
the full flow:

    verify signature -> idempotency guard -> claim UNUSED voucher
    -> provision hidden username in RADIUS -> bind active MAC
    -> mark USED -> SMS the full voucher code
"""

from __future__ import annotations

from app.vouchers.application.commands.process_payment_webhook import (
    ProcessPaymentWebhook as ProcessPaymentAllocation,
    ProcessPaymentWebhookResult as PaymentAllocationResult,
)

__all__ = ["ProcessPaymentAllocation", "PaymentAllocationResult"]
