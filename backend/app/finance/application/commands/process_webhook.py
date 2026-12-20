"""ProcessWebhook: verify ExpressPay -> mark SUCCESS -> emit event.

Idempotency: the reference is unique in MySQL, and a webhook that finds an
already-SUCCESS row returns ``duplicate`` without provisioning again.

Provisioning isolation: publisher failures are logged but never roll the ledger
back - the customer's money is recorded as received.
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
from app.finance.domain.entities.transaction import Transaction, TransactionStatus
from app.finance.domain.exceptions import InvalidWebhookPayload
from app.finance.domain.repositories.transaction_repository import (
    TransactionRepository,
)
from app.finance.domain.value_objects.money import Money
from app.finance.infrastructure.payment.express_pay_gateway import (
    FinancePaymentGateway,
    WebhookPayment,
)
from app.shared.clock import utcnow

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ProcessWebhookResult:
    status: str  # "processed" | "duplicate" | "ignored"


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

        transaction = self._repository.get_by_ref(reference)
        if transaction is None:
            transaction = self._record_from_webhook(payment, reference)

        if transaction.status is TransactionStatus.SUCCESS:
            return ProcessWebhookResult(status="duplicate")

        # expressPay's post-url has no result: Query the token (STEP 4a).
        if payment.token:
            verification = self._gateway.verify_payment(payment.token)
            if verification.status == "failed":
                transaction.mark_failed()
                self._repository.update(transaction)
                return ProcessWebhookResult(status="ignored")
            if verification.status == "pending":
                return ProcessWebhookResult(status="ignored")

        if not payment.successful:
            transaction.mark_failed()
            self._repository.update(transaction)
            return ProcessWebhookResult(status="ignored")

        transaction.mark_success(paid_at=self._clock())
        self._repository.update(transaction)

        self._publish_safely(transaction)
        return ProcessWebhookResult(status="processed")

    # ------------------------------------------------------------ internals --
    def _record_from_webhook(
        self, payment: WebhookPayment, reference: str
    ) -> Transaction:
        """Recover a ledger row if the checkout call never recorded one."""
        transaction = Transaction(
            id=None,
            express_pay_ref=reference,
            amount=Money.from_minor(payment.amount_minor or 0),
            mac_address=payment.mac_address,
            plan_id=payment.plan_id,
            phone=payment.phone,
            express_pay_token=payment.token,
        )
        return self._repository.add(transaction)

    def _publish_safely(self, transaction: Transaction) -> None:
        if transaction.id is None:  # pragma: no cover - persisted above
            return
        if not transaction.plan_id or not transaction.mac_address:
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
            self._publisher.publish(event)
        except Exception:
            # The ledger stays SUCCESS; the voucher context owns the fallback.
            logger.exception(
                "Post-payment provisioning failed for %s",
                transaction.express_pay_ref,
            )
