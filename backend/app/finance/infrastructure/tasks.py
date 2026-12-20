"""Celery tasks for the Finance context."""

from __future__ import annotations

import logging

from app.celery.celery import celery
from app.finance.application.commands.reconcile_pending import ReconcilePending
from app.finance.infrastructure.payment.express_pay_gateway import (
    ExpressPayFinanceGateway,
)
from app.finance.infrastructure.persistence.sqlalchemy.transaction_repo import (
    SqlAlchemyTransactionRepository,
)
from app.shared.persistence.base import get_session_factory
from app.vouchers.application.handlers.payment_succeeded import (
    build_payment_succeeded_publisher,
)

logger = logging.getLogger(__name__)


@celery.task(name="finance.reconcile_pending_transactions")
def reconcile_pending_transactions(limit: int = 100) -> dict[str, int]:
    """Ask ExpressPay about PENDING payments older than 10 minutes."""
    session = get_session_factory()()
    try:
        handler = ReconcilePending(
            gateway=ExpressPayFinanceGateway(),
            repository=SqlAlchemyTransactionRepository(session),
            publisher=build_payment_succeeded_publisher(session),
            older_than_minutes=10,
            limit=limit,
        )
        result = handler.handle()
        session.commit()
        logger.info(
            "Reconciled %s pending payments (%s confirmed, %s failed)",
            result.checked,
            result.confirmed,
            result.failed,
        )
        return {
            "checked": result.checked,
            "confirmed": result.confirmed,
            "failed": result.failed,
        }
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
