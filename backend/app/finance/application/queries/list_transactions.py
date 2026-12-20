"""ListTransactions query (read-only, paginated)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.finance.application.dto import TransactionDTO, TransactionPage
from app.finance.domain.entities.transaction import TransactionStatus
from app.finance.domain.repositories.transaction_repository import (
    TransactionRepository,
)

MAX_PAGE_SIZE = 200


@dataclass(frozen=True, slots=True)
class ListTransactionsQuery:
    start_date: datetime | None = None
    end_date: datetime | None = None
    status: TransactionStatus | None = None
    plan_id: int | None = None
    page: int = 1
    page_size: int = 50


class ListTransactionsHandler:
    def __init__(self, repository: TransactionRepository) -> None:
        self._repository = repository

    def handle(self, query: ListTransactionsQuery) -> TransactionPage:
        page = max(1, query.page)
        page_size = min(max(1, query.page_size), MAX_PAGE_SIZE)
        items, total = self._repository.list(
            start_date=query.start_date,
            end_date=query.end_date,
            status=query.status,
            plan_id=query.plan_id,
            offset=(page - 1) * page_size,
            limit=page_size,
        )
        return TransactionPage(
            items=[TransactionDTO.from_entity(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
        )
