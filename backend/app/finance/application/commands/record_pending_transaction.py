"""RecordPendingTransaction: frontend started an ExpressPay checkout."""

from __future__ import annotations

from dataclasses import dataclass

from app.finance.application.dto import TransactionDTO
from app.finance.domain.entities.transaction import Transaction
from app.finance.domain.repositories.transaction_repository import (
    TransactionRepository,
)
from app.finance.domain.value_objects.money import Money


@dataclass(frozen=True, slots=True)
class RecordPendingTransactionCommand:
    express_pay_ref: str
    amount_minor: int
    mac_address: str | None = None
    plan_id: int | None = None
    phone: str | None = None
    express_pay_token: str | None = None


class RecordPendingTransactionHandler:
    def __init__(self, repository: TransactionRepository) -> None:
        self._repository = repository

    def handle(self, command: RecordPendingTransactionCommand) -> TransactionDTO:
        transaction = Transaction(
            id=None,
            express_pay_ref=command.express_pay_ref,
            amount=Money.from_minor(command.amount_minor),
            mac_address=command.mac_address,
            plan_id=command.plan_id,
            phone=command.phone,
            express_pay_token=command.express_pay_token,
        )
        return TransactionDTO.from_entity(self._repository.add(transaction))
