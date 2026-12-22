"""ReconcilePending: find orphaned PENDING payments and ask ExpressPay.

A PENDING row older than 10 minutes is ambiguous: the webhook may have been
lost (or the customer abandoned checkout). Querying ExpressPay directly is the
source of truth; a paid answer marks the ledger SUCCESS and emits the normal
`PaymentSucceededEvent`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.finance.application.commands.process_webhook import (
    fulfill_transaction,
    validate_payment_verification,
)
from app.finance.application.events import PaymentSucceededPublisher
from app.finance.domain.exceptions import InvalidWebhookPayload
from app.finance.domain.repositories.transaction_repository import (
    TransactionRepository,
)
from app.finance.infrastructure.payment.express_pay_gateway import (
    FinancePaymentGateway,
)
from app.shared.clock import utcnow

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ReconcilePendingResult:
    checked: int
    confirmed: int
    failed: int


class ReconcilePending:
    def __init__(
        self,
        *,
        gateway: FinancePaymentGateway,
        repository: TransactionRepository,
        publisher: PaymentSucceededPublisher,
        older_than_minutes: int = 10,
        limit: int = 100,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._gateway = gateway
        self._repository = repository
        self._publisher = publisher
        self._older_than = timedelta(minutes=max(1, older_than_minutes))
        self._limit = max(1, limit)
        self._clock = clock

    def handle(self) -> ReconcilePendingResult:
        now = self._clock()
        pending = self._repository.pending_before(
            cutoff=now - self._older_than, limit=self._limit
        )

        confirmed = 0
        failed = 0
        for transaction in pending:
            try:
                verification = self._gateway.verify_payment(
                    transaction.express_pay_token or ""
                )
                if verification.status == "failed":
                    transaction.mark_failed()
                    self._repository.update(transaction)
                    failed += 1
                    continue
                if verification.status != "paid":
                    continue
                validate_payment_verification(transaction, verification)
            except InvalidWebhookPayload:
                logger.exception(
                    "ExpressPay verification mismatch for %s",
                    transaction.express_pay_ref,
                )
                continue

            transaction.mark_success(paid_at=now)
            self._repository.update(transaction)
            fulfill_transaction(
                transaction=transaction,
                publisher=self._publisher,
                repository=self._repository,
            )
            confirmed += 1

        return ReconcilePendingResult(
            checked=len(pending), confirmed=confirmed, failed=failed
        )
