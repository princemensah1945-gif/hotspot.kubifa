"""DTOs for the Finance context."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.finance.domain.entities.transaction import Transaction


@dataclass(frozen=True, slots=True)
class TransactionDTO:
    id: int
    express_pay_ref: str
    amount_minor: int
    amount_ghs: str
    currency: str
    status: str
    mac_address: str | None
    plan_id: int | None
    phone: str | None
    paid_at: datetime | None
    created_at: datetime | None
    updated_at: datetime | None
    fulfillment_status: str = "PENDING"
    voucher_id: int | None = None
    fulfilled_at: datetime | None = None
    fulfillment_attempts: int = 0
    last_fulfillment_error: str | None = None

    @classmethod
    def from_entity(cls, transaction: Transaction) -> "TransactionDTO":
        if transaction.id is None:
            raise ValueError("Transaction must be persisted before it is returned.")
        return cls(
            id=transaction.id,
            express_pay_ref=transaction.express_pay_ref,
            amount_minor=transaction.amount.amount_minor,
            amount_ghs=str(transaction.amount.amount_ghs),
            currency=transaction.amount.currency,
            status=transaction.status.value,
            mac_address=transaction.mac_address,
            plan_id=transaction.plan_id,
            phone=transaction.phone,
            paid_at=transaction.paid_at,
            created_at=transaction.created_at,
            updated_at=transaction.updated_at,
            fulfillment_status=transaction.fulfillment_status.value,
            voucher_id=transaction.voucher_id,
            fulfilled_at=transaction.fulfilled_at,
            fulfillment_attempts=transaction.fulfillment_attempts,
            last_fulfillment_error=transaction.last_fulfillment_error,
        )


@dataclass(frozen=True, slots=True)
class FinanceMetricsDTO:
    """Revenue cards for one period plus the fixed week/month windows.

    `revenue_*_momo` comes from the ExpressPay ledger; `revenue_*_voucher`
    counts only successful MANUAL redemptions - an ONLINE redemption is the
    fulfilment of a payment already counted in the momo number.
    """

    period: str
    period_start: str
    period_end: str
    revenue_period_ghs: str
    revenue_period_momo_ghs: str
    revenue_period_voucher_ghs: str
    revenue_week_ghs: str
    revenue_week_momo_ghs: str
    revenue_week_voucher_ghs: str
    revenue_month_ghs: str
    revenue_month_momo_ghs: str
    revenue_month_voucher_ghs: str
    failed_count: int
    failed_amount_ghs: str
    transactions_period: int
    revenue_today_ghs: str
    revenue_today_voucher_ghs: str
    transactions_today: int
    average_order_value_ghs: str


def minor_to_ghs(amount_minor: int) -> str:
    return _ghs(amount_minor)


@dataclass(frozen=True, slots=True)
class TransactionPage:
    items: list[TransactionDTO]
    total: int
    page: int
    page_size: int


def _ghs(minor: int) -> str:
    return str((Decimal(minor) / 100).quantize(Decimal("0.01")))

