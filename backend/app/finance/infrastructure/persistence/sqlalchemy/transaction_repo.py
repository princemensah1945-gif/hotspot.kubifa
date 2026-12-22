"""SQLAlchemy adapter for the Finance ledger."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.finance.domain.entities.transaction import (
    FulfillmentStatus,
    Transaction,
    TransactionStatus,
)
from app.finance.domain.exceptions import DuplicateTransaction, TransactionNotFound
from app.finance.domain.value_objects.money import Money
from app.finance.infrastructure.persistence.sqlalchemy.models import (
    TransactionModel,
)


class SqlAlchemyTransactionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ----------------------------------------------------------- mutations --
    def add(self, transaction: Transaction) -> Transaction:
        model = TransactionModel(
            express_pay_ref=transaction.express_pay_ref,
            amount_minor=transaction.amount.amount_minor,
            currency=transaction.amount.currency,
            status=transaction.status.value,
            mac_address=transaction.mac_address,
            plan_id=transaction.plan_id,
            phone=transaction.phone,
            express_pay_token=transaction.express_pay_token,
            paid_at=transaction.paid_at,
            fulfillment_status=transaction.fulfillment_status.value,
            voucher_id=transaction.voucher_id,
            fulfilled_at=transaction.fulfilled_at,
            fulfillment_attempts=transaction.fulfillment_attempts,
            last_fulfillment_error=transaction.last_fulfillment_error,
        )
        self._session.add(model)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise DuplicateTransaction() from exc
        return _to_entity(model)

    def update(self, transaction: Transaction) -> Transaction:
        if transaction.id is None:
            raise TransactionNotFound()
        model = self._session.get(TransactionModel, transaction.id)
        if model is None:
            raise TransactionNotFound()

        model.status = transaction.status.value
        model.paid_at = transaction.paid_at
        model.mac_address = transaction.mac_address
        model.plan_id = transaction.plan_id
        model.phone = transaction.phone
        model.express_pay_token = transaction.express_pay_token
        model.fulfillment_status = transaction.fulfillment_status.value
        model.voucher_id = transaction.voucher_id
        model.fulfilled_at = transaction.fulfilled_at
        model.fulfillment_attempts = transaction.fulfillment_attempts
        model.last_fulfillment_error = transaction.last_fulfillment_error
        self._session.flush()
        return _to_entity(model)

    # ------------------------------------------------------------- queries --
    def get(self, transaction_id: int) -> Transaction | None:
        model = self._session.get(TransactionModel, transaction_id)
        return _to_entity(model) if model is not None else None

    def get_by_ref(self, express_pay_ref: str) -> Transaction | None:
        model = self._session.execute(
            select(TransactionModel).where(
                TransactionModel.express_pay_ref == express_pay_ref
            )
        ).scalar_one_or_none()
        return _to_entity(model) if model is not None else None

    def get_by_ref_for_update(self, express_pay_ref: str) -> Transaction | None:
        model = self._session.execute(
            select(TransactionModel)
            .where(TransactionModel.express_pay_ref == express_pay_ref)
            .with_for_update()
        ).scalar_one_or_none()
        return _to_entity(model) if model is not None else None

    def list(
        self,
        *,
        start_date: datetime | None,
        end_date: datetime | None,
        status: TransactionStatus | None,
        plan_id: int | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Transaction], int]:
        filters = []
        if start_date is not None:
            filters.append(TransactionModel.created_at >= start_date)
        if end_date is not None:
            filters.append(TransactionModel.created_at <= end_date)
        if status is not None:
            filters.append(TransactionModel.status == status.value)
        if plan_id is not None:
            filters.append(TransactionModel.plan_id == plan_id)

        total = self._session.execute(
            select(func.count()).select_from(TransactionModel).where(*filters)
        ).scalar_one()
        rows = (
            self._session.execute(
                select(TransactionModel)
                .where(*filters)
                .order_by(TransactionModel.created_at.desc(), TransactionModel.id.desc())
                .offset(offset)
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows], int(total)

    def aggregates(
        self, *, day_start: datetime, month_start: datetime
    ) -> dict[str, int]:
        success = TransactionStatus.SUCCESS.value
        row = self._session.execute(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (
                                (TransactionModel.status == success)
                                & (TransactionModel.paid_at >= day_start),
                                TransactionModel.amount_minor,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                (TransactionModel.status == success)
                                & (TransactionModel.paid_at >= month_start),
                                TransactionModel.amount_minor,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (TransactionModel.created_at >= day_start, 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.avg(
                        case(
                            (
                                (TransactionModel.status == success)
                                & (TransactionModel.paid_at >= month_start),
                                TransactionModel.amount_minor,
                            ),
                            else_=None,
                        )
                    ),
                    0,
                ),
            )
        ).one()

        return {
            "revenue_today": int(row[0] or 0),
            "revenue_month": int(row[1] or 0),
            "transactions_today": int(row[2] or 0),
            "average_order_value": int(round(float(row[3] or 0))),
        }

    def window_aggregates(
        self, *, start: datetime, end: datetime
    ) -> dict[str, int]:
        """Aggregates for one local-time window (naive UTC bounds).

        Revenue follows `paid_at` (the moment money was confirmed); counts of
        failed/attempted rows follow `created_at`, because a declined payment
        never gets a `paid_at`.
        """
        success = TransactionStatus.SUCCESS.value
        failed = TransactionStatus.FAILED.value
        amount = TransactionModel.amount_minor
        paid = TransactionModel.paid_at
        created = TransactionModel.created_at

        success_in_window = (
            (TransactionModel.status == success) & (paid >= start) & (paid < end)
        )
        failed_in_window = (
            (TransactionModel.status == failed)
            & (created >= start)
            & (created < end)
        )
        created_in_window = (created >= start) & (created < end)

        row = self._session.execute(
            select(
                func.coalesce(
                    func.sum(case((success_in_window, amount), else_=0)), 0
                ),
                func.coalesce(func.sum(case((success_in_window, 1), else_=0)), 0),
                func.coalesce(func.sum(case((failed_in_window, 1), else_=0)), 0),
                func.coalesce(
                    func.sum(case((failed_in_window, amount), else_=0)), 0
                ),
                func.coalesce(func.sum(case((created_in_window, 1), else_=0)), 0),
            )
        ).one()

        return {
            "success_minor": int(row[0] or 0),
            "success_count": int(row[1] or 0),
            "failed_count": int(row[2] or 0),
            "failed_minor": int(row[3] or 0),
            "all_count": int(row[4] or 0),
        }

    def pending_before(
        self, *, cutoff: datetime, limit: int
    ) -> list[Transaction]:
        rows = (
            self._session.execute(
                select(TransactionModel)
                .where(
                    TransactionModel.status == TransactionStatus.PENDING.value,
                    TransactionModel.created_at < cutoff,
                )
                .order_by(TransactionModel.created_at.asc())
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows]

    def unfulfilled_success(self, *, limit: int) -> list[Transaction]:
        rows = (
            self._session.execute(
                select(TransactionModel)
                .where(
                    TransactionModel.status == TransactionStatus.SUCCESS.value,
                    TransactionModel.fulfillment_status
                    != FulfillmentStatus.DONE.value,
                )
                .order_by(TransactionModel.created_at.asc())
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows]


def _to_entity(model: TransactionModel) -> Transaction:
    return Transaction(
        id=model.id,
        express_pay_ref=model.express_pay_ref,
        amount=Money(amount_minor=model.amount_minor, currency=model.currency),
        status=TransactionStatus(model.status),
        mac_address=model.mac_address,
        plan_id=model.plan_id,
        phone=model.phone,
        express_pay_token=model.express_pay_token,
        paid_at=model.paid_at,
        created_at=model.created_at,
        updated_at=model.updated_at,
        fulfillment_status=FulfillmentStatus(model.fulfillment_status),
        voucher_id=model.voucher_id,
        fulfilled_at=model.fulfilled_at,
        fulfillment_attempts=model.fulfillment_attempts,
        last_fulfillment_error=model.last_fulfillment_error,
    )
