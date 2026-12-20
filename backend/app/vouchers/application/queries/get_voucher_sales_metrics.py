"""Windowed voucher-sale metrics for the Finance cards."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.vouchers.domain.repositories.voucher_transaction_repository import (
    VoucherTransactionRepository,
)


@dataclass(frozen=True, slots=True)
class VoucherSalesMetrics:
    #: Successful MANUAL redemptions - the only voucher money Finance counts.
    revenue_minor: int
    #: Successful ONLINE redemptions: fulfilment of a payment already counted.
    online_minor: int
    success_count: int
    #: Every FAILED attempt in the window, both channels.
    failed_count: int
    #: Amount attached to MANUAL failures (money that never arrived).
    failed_amount_minor: int
    already_active_count: int


class GetVoucherSalesMetricsHandler:
    def __init__(self, repository: VoucherTransactionRepository) -> None:
        self._repository = repository

    def handle(self, *, start: datetime, end: datetime) -> VoucherSalesMetrics:
        values = self._repository.metrics(start=start, end=end)
        return VoucherSalesMetrics(
            revenue_minor=values.get("success_manual_minor", 0),
            online_minor=values.get("success_online_minor", 0),
            success_count=values.get("success_count", 0),
            failed_count=values.get("failed_count", 0),
            failed_amount_minor=values.get("failed_manual_minor", 0),
            already_active_count=values.get("already_active_count", 0),
        )
