"""Repository port for the Finance ledger."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from app.finance.domain.entities.transaction import Transaction, TransactionStatus


class TransactionRepository(Protocol):
    def add(self, transaction: Transaction) -> Transaction:
        """Persist a new transaction; raises `DuplicateTransaction`."""
        ...

    def update(self, transaction: Transaction) -> Transaction:
        """Persist a status change; raises `TransactionNotFound`."""
        ...

    def get(self, transaction_id: int) -> Transaction | None: ...

    def get_by_ref(self, express_pay_ref: str) -> Transaction | None: ...

    def get_by_ref_for_update(
        self, express_pay_ref: str
    ) -> Transaction | None: ...

    def list(
        self,
        *,
        start_date: datetime | None,
        end_date: datetime | None,
        status: TransactionStatus | None,
        plan_id: int | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Transaction], int]: ...

    def aggregates(
        self, *, day_start: datetime, month_start: datetime
    ) -> dict[str, int]:
        """Return revenue/count/average aggregates using SQL only.

        Keys: ``revenue_today``, ``revenue_month``, ``transactions_today``,
        ``average_order_value`` - all in minor units (or counts).
        """
        ...

    def window_aggregates(
        self, *, start: datetime, end: datetime
    ) -> dict[str, int]:
        """Aggregates for one local-time window (naive UTC bounds).

        Keys: ``success_minor``, ``success_count``, ``failed_count``,
        ``failed_minor``, ``all_count``.
        """
        ...

    def pending_before(
        self, *, cutoff: datetime, limit: int
    ) -> list[Transaction]:
        """PENDING transactions created before ``cutoff`` (oldest first)."""
        ...

    def unfulfilled_success(self, *, limit: int) -> list[Transaction]:
        """SUCCESS transactions whose voucher fulfillment is not DONE."""
        ...
