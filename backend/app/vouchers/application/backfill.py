"""One-off backfill: audit rows for redemptions made before the table existed.

The Global Ledger reads `voucher_transactions`; vouchers redeemed before that
table was introduced (e.g. "Do Start", used 08:10) have no row and therefore
never appeared there or in the voucher revenue cards.

Run inside the backend container (idempotent, safe to repeat):

    python -m app.vouchers.application.backfill
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.shared.persistence.base import session_scope
from app.vouchers.infrastructure.persistence.sqlalchemy.voucher_transaction_repo import (
    SqlAlchemyVoucherTransactionRepository,
)


def run_backfill(session: Session) -> int:
    return SqlAlchemyVoucherTransactionRepository(session).backfill_used()


if __name__ == "__main__":  # pragma: no cover - operational entry point
    with session_scope() as session:
        count = run_backfill(session)
    print(f"voucher_transactions backfilled: {count}")
