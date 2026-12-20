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

from app.finance.application.events import (
    PaymentSucceededEvent,
    PaymentSucceededPublisher,
)
from app.finance.domain.entities.transaction import Transaction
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
            verification = self._gateway.verify_payment(
                transaction.express_pay_token or ""
            )
            if verification.status == "paid":
                self._confirm(transaction, now)
                confirmed += 1
            elif verification.status == "failed":
                transaction.mark_failed()
                self._repository.update(transaction)
                failed += 1
            # "pending": leave it for the next run.

        return ReconcilePendingResult(
            checked=len(pending), confirmed=confirmed, failed=failed
        )

    def _confirm(self, transaction: Transaction, now: datetime) -> None:
        transaction.mark_success(paid_at=now)
        self._repository.update(transaction)
        if transaction.id is None or not transaction.plan_id or not transaction.mac_address:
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
            logger.exception(
                "Reconciled payment %s but provisioning failed",
                transaction.express_pay_ref,
            )
