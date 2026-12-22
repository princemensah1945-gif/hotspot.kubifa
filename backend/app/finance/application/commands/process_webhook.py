"""ProcessWebhook: verify ExpressPay -> mark SUCCESS -> durable fulfillment.

The webhook body is never trusted as proof of payment. The stored transaction
token is always queried through ExpressPay, and the response must match the
ledger's reference, amount and currency before SUCCESS is recorded.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime

from app.finance.application.events import (
    PaymentSucceededEvent,
    PaymentSucceededPublisher,
)
from app.finance.domain.entities.transaction import (
    FulfillmentStatus,
    Transaction,
    TransactionStatus,
)
from app.finance.domain.exceptions import InvalidWebhookPayload
from app.finance.domain.repositories.transaction_repository import (
    TransactionRepository,
)
from app.finance.infrastructure.payment.express_pay_gateway import (
    FinancePaymentGateway,
    PaymentVerification,
    WebhookPayment,
)
from app.shared.clock import utcnow

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ProcessWebhookResult:
    status: str  # "processed" | "duplicate" | "ignored"


def validate_payment_verification(
    transaction: Transaction, verification: PaymentVerification
) -> None:
    """Reject a paid query response that does not match this ledger row."""
    if verification.status != "paid":
        return

    if not transaction.express_pay_token:
        raise InvalidWebhookPayload("Payment verification token is missing.")

    if (
        not verification.reference
        or verification.reference.strip() != transaction.express_pay_ref
    ):
        raise InvalidWebhookPayload("Payment provider reference mismatch.")

    if (
        verification.amount_minor is None
        or verification.amount_minor != transaction.amount.amount_minor
    ):
        raise InvalidWebhookPayload("Payment amount mismatch.")

    if (
        not verification.currency
        or verification.currency.strip().upper()
        != transaction.amount.currency.upper()
    ):
        raise InvalidWebhookPayload("Payment currency mismatch.")


def fulfill_transaction(
    *,
    transaction: Transaction,
    publisher: PaymentSucceededPublisher,
    repository: TransactionRepository,
) -> None:
    """Publish the success event and persist whether provisioning succeeded.

    The ledger row stays SUCCESS even if publishing fails; the retry task will
    pick up the row because `fulfillment_status != DONE`.
    """
    if transaction.id is None:
        return
    if transaction.fulfillment_status is FulfillmentStatus.DONE:
        return

    if not transaction.plan_id or not transaction.mac_address:
        transaction.mark_fulfillment_failed("Payment has no plan/MAC.")
        repository.update(transaction)
        logger.warning(
            "Payment %s has no plan/MAC; voucher provisioning skipped.",
            transaction.express_pay_ref,
        )
        return

    event = PaymentSucceededEvent(
        transaction_id=transaction.id,
        reference=transaction.express_pay_ref,
        mac_address=transaction.mac_address,
        plan_id=transaction.plan_id,
        amount_minor=transaction.amount.amount_minor,
        phone=transaction.phone,
    )
    try:
        voucher_id = publisher.publish(event)
    except Exception as exc:  # noqa: BLE001
        transaction.mark_fulfillment_failed(str(exc))
        repository.update(transaction)
        logger.exception(
            "Post-payment provisioning failed for %s",
            transaction.express_pay_ref,
        )
        return

    transaction.mark_fulfilled(voucher_id=voucher_id, fulfilled_at=utcnow())
    repository.update(transaction)


class ProcessWebhook:
    def __init__(
        self,
        *,
        gateway: FinancePaymentGateway,
        repository: TransactionRepository,
        publisher: PaymentSucceededPublisher,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._gateway = gateway
        self._repository = repository
        self._publisher = publisher
        self._clock = clock

    def execute(
        self, *, raw_body: bytes, headers: Mapping[str, str]
    ) -> ProcessWebhookResult:
        payment: WebhookPayment = self._gateway.parse_webhook(
            raw_body=raw_body, headers=headers
        )
        reference = (payment.reference or "").strip()
        if not reference:
            raise InvalidWebhookPayload("Payment reference is missing.")

        locker = getattr(self._repository, "get_by_ref_for_update", None)
        transaction = (
            locker(reference)
            if callable(locker)
            else self._repository.get_by_ref(reference)
        )
        if transaction is None:
            raise InvalidWebhookPayload("Unknown payment reference.")

        if transaction.status is TransactionStatus.SUCCESS:
            return ProcessWebhookResult(status="duplicate")

        # A token supplied by the webhook must match the token stored at
        # checkout; the stored token is the one used for verification.
        if payment.token and payment.token != (transaction.express_pay_token or ""):
            raise InvalidWebhookPayload("Payment token mismatch.")
        if not transaction.express_pay_token:
            raise InvalidWebhookPayload("Payment verification token is missing.")

        verification = self._gateway.verify_payment(transaction.express_pay_token)

        if verification.status == "failed":
            transaction.mark_failed()
            self._repository.update(transaction)
            return ProcessWebhookResult(status="ignored")
        if verification.status != "paid":
            return ProcessWebhookResult(status="ignored")

        validate_payment_verification(transaction, verification)

        transaction.mark_success(paid_at=self._clock())
        self._repository.update(transaction)
        fulfill_transaction(
            transaction=transaction,
            publisher=self._publisher,
            repository=self._repository,
        )
        return ProcessWebhookResult(status="processed")
