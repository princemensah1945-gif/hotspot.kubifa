"""Transaction aggregate: the read-only Finance ledger row."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.finance.domain.exceptions import InvalidTransaction
from app.finance.domain.value_objects.money import Money


class TransactionStatus(StrEnum):
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


@dataclass(slots=True)
class Transaction:
    """One ExpressPay payment attempt.

    There is no REFUNDED state by design: Kojo's Hotspot does not issue
    refunds, and gateway fees are not tracked (gross revenue only).
    """

    id: int | None
    express_pay_ref: str
    amount: Money
    status: TransactionStatus | str = TransactionStatus.PENDING
    mac_address: str | None = None
    plan_id: int | None = None
    phone: str | None = None
    # expressPay token from submit.php, required to Query the final status.
    express_pay_token: str | None = None
    paid_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.express_pay_ref = (self.express_pay_ref or "").strip()
        if not self.express_pay_ref:
            raise InvalidTransaction("An ExpressPay reference is required.")
        if isinstance(self.status, str):
            self.status = TransactionStatus(self.status)
        if self.mac_address is not None:
            self.mac_address = self.mac_address.strip() or None
        if self.phone is not None:
            self.phone = self.phone.strip() or None
        if self.express_pay_token is not None:
            self.express_pay_token = self.express_pay_token.strip() or None

    # ------------------------------------------------------------ behaviour --
    def mark_success(self, *, paid_at: datetime) -> None:
        if self.status is TransactionStatus.SUCCESS:
            return
        self.status = TransactionStatus.SUCCESS
        self.paid_at = paid_at

    def mark_failed(self) -> None:
        if self.status is TransactionStatus.SUCCESS:
            raise InvalidTransaction("A successful payment cannot be marked failed.")
        self.status = TransactionStatus.FAILED

    @property
    def is_success(self) -> bool:
        return self.status is TransactionStatus.SUCCESS
