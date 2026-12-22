"""Persistence port for voucher redemption attempts."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from app.vouchers.domain.entities.voucher_transaction import VoucherTransaction


class VoucherTransactionRepository(Protocol):
    def add(self, transaction: VoucherTransaction) -> VoucherTransaction:
        """Persist one attempt and return it with its id."""
        ...

    def commit(self) -> None:
        """Persist pending rows immediately.

        Needed on the failure path: the request session is rolled back when the
        handler raises (a 409 to the customer), which would otherwise discard
        the very audit row that explains the failure.
        """
        ...

    def get_success_by_payment_ref(
        self, payment_ref: str
    ) -> VoucherTransaction | None:
        """Return the SUCCESS audit row for a payment reference, if any."""
        ...

    def list(
        self,
        *,
        start: datetime,
        end: datetime,
        result: str | None,
        channel: str | None,
        plan_id: int | None,
        offset: int,
        limit: int,
    ) -> tuple[list[VoucherTransaction], int]:
        """Return ``(items, total)`` for the requested page, newest first."""
        ...

    def metrics(self, *, start: datetime, end: datetime) -> dict[str, int]:
        """Windowed sums used by the Finance cards.

        Keys: ``success_manual_minor``, ``success_online_minor``,
        ``success_count``, ``failed_count``, ``failed_manual_minor``,
        ``already_active_count``.
        """
        ...
