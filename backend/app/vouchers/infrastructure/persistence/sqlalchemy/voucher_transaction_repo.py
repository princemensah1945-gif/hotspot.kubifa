"""SQLAlchemy implementation of `VoucherTransactionRepository`."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import case, func, select, text
from sqlalchemy.orm import Session

from app.vouchers.domain.entities.voucher import VoucherStatus
from app.vouchers.domain.entities.voucher_transaction import (
    CHANNEL_MANUAL,
    CHANNEL_ONLINE,
    RESULT_ALREADY_ACTIVE,
    RESULT_FAILED,
    RESULT_SUCCESS,
    VoucherTransaction,
)
from app.vouchers.infrastructure.persistence.sqlalchemy.models import (
    VoucherModel,
    VoucherTransactionModel,
)
from app.plans.infrastructure.persistence.sqlalchemy.models import PlanModel


class SqlAlchemyVoucherTransactionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, transaction: VoucherTransaction) -> VoucherTransaction:
        row = VoucherTransactionModel(
            voucher_id=transaction.voucher_id,
            code=transaction.code,
            branch_id=transaction.branch_id,
            plan_id=transaction.plan_id,
            plan_name=transaction.plan_name,
            mac_address=transaction.mac_address,
            amount_minor=transaction.amount_minor,
            currency=transaction.currency,
            channel=transaction.channel,
            payment_ref=transaction.payment_ref,
            result=transaction.result,
            failure_reason=transaction.failure_reason,
            occurred_at=transaction.occurred_at,
        )
        self._session.add(row)
        self._session.flush()
        transaction.id = row.id
        transaction.created_at = row.created_at
        return transaction

    def commit(self) -> None:
        self._session.commit()

    def get_success_by_payment_ref(
        self, payment_ref: str
    ) -> VoucherTransaction | None:
        row = self._session.execute(
            select(VoucherTransactionModel)
            .where(
                VoucherTransactionModel.payment_ref == payment_ref,
                VoucherTransactionModel.result == RESULT_SUCCESS,
            )
            .order_by(VoucherTransactionModel.id.asc())
            .limit(1)
        ).scalar_one_or_none()
        return _to_entity(row) if row is not None else None

    def backfill_used(self) -> int:
        """Create SUCCESS rows for USED vouchers that predate this table.

        Idempotent: vouchers that already have an audit row are skipped.
        `channel` is ONLINE when a successful payment exists for the same
        plan/MAC within ten minutes of `used_at`, MANUAL otherwise.
        """
        missing = self._session.execute(
            select(
                VoucherModel.id,
                VoucherModel.code,
                VoucherModel.branch_id,
                VoucherModel.plan_id,
                PlanModel.name,
                VoucherModel.mac_address,
                PlanModel.price_minor,
                PlanModel.currency,
                VoucherModel.used_at,
            )
            .join(PlanModel, PlanModel.id == VoucherModel.plan_id)
            .outerjoin(
                VoucherTransactionModel,
                VoucherTransactionModel.voucher_id == VoucherModel.id,
            )
            .where(
                VoucherModel.status.in_(
                    [VoucherStatus.USED, VoucherStatus.IN_USE]
                ),
                VoucherModel.used_at.is_not(None),
                VoucherTransactionModel.id.is_(None),
            )
        ).all()

        inserted = 0
        for row in missing:
            paid = self._session.execute(
                text(
                    "select 1 from transactions where plan_id=:p "
                    "and mac_address=:m and status='SUCCESS' "
                    "and paid_at between :a and :b limit 1"
                ),
                {
                    "p": row.plan_id,
                    "m": row.mac_address,
                    "a": row.used_at - timedelta(minutes=10),
                    "b": row.used_at + timedelta(minutes=10),
                },
            ).first()
            self._session.add(
                VoucherTransactionModel(
                    voucher_id=row.id,
                    code=row.code,
                    branch_id=row.branch_id,
                    plan_id=row.plan_id,
                    plan_name=row.name,
                    mac_address=row.mac_address,
                    amount_minor=int(row.price_minor or 0),
                    currency=row.currency or "GHS",
                    channel=CHANNEL_ONLINE if paid is not None else CHANNEL_MANUAL,
                    result=RESULT_SUCCESS,
                    occurred_at=row.used_at,
                )
            )
            inserted += 1

        self._session.flush()
        return inserted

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
        filters = self._filters(
            start=start, end=end, result=result, channel=channel, plan_id=plan_id
        )
        total = self._session.execute(
            select(func.count()).select_from(VoucherTransactionModel).where(*filters)
        ).scalar_one()
        rows = (
            self._session.execute(
                select(VoucherTransactionModel)
                .where(*filters)
                .order_by(
                    VoucherTransactionModel.occurred_at.desc(),
                    VoucherTransactionModel.id.desc(),
                )
                .offset(offset)
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows], int(total)

    def metrics(self, *, start: datetime, end: datetime) -> dict[str, int]:
        success = VoucherTransactionModel.result == RESULT_SUCCESS
        failed = VoucherTransactionModel.result == RESULT_FAILED
        manual = VoucherTransactionModel.channel == CHANNEL_MANUAL
        in_window = (
            VoucherTransactionModel.occurred_at >= start,
            VoucherTransactionModel.occurred_at < end,
        )
        row = self._session.execute(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (success & manual, VoucherTransactionModel.amount_minor),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(case((success & ~manual, VoucherTransactionModel.amount_minor), else_=0)),
                    0,
                ),
                func.coalesce(func.sum(case((success, 1), else_=0)), 0),
                func.coalesce(func.sum(case((failed, 1), else_=0)), 0),
                func.coalesce(
                    func.sum(case((failed & manual, VoucherTransactionModel.amount_minor), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                VoucherTransactionModel.result
                                == RESULT_ALREADY_ACTIVE,
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
            ).where(*in_window)
        ).one()
        return {
            "success_manual_minor": int(row[0] or 0),
            "success_online_minor": int(row[1] or 0),
            "success_count": int(row[2] or 0),
            "failed_count": int(row[3] or 0),
            "failed_manual_minor": int(row[4] or 0),
            "already_active_count": int(row[5] or 0),
        }

    @staticmethod
    def _filters(
        *,
        start: datetime,
        end: datetime,
        result: str | None,
        channel: str | None,
        plan_id: int | None,
    ) -> tuple:
        filters = [
            VoucherTransactionModel.occurred_at >= start,
            VoucherTransactionModel.occurred_at < end,
        ]
        if result:
            filters.append(VoucherTransactionModel.result == result)
        if channel:
            filters.append(VoucherTransactionModel.channel == channel)
        if plan_id is not None:
            filters.append(VoucherTransactionModel.plan_id == plan_id)
        return tuple(filters)


def _to_entity(row: VoucherTransactionModel) -> VoucherTransaction:
    return VoucherTransaction(
        id=row.id,
        voucher_id=row.voucher_id,
        code=row.code,
        branch_id=row.branch_id,
        plan_id=row.plan_id,
        plan_name=row.plan_name,
        mac_address=row.mac_address,
        amount_minor=row.amount_minor,
        currency=row.currency,
        channel=row.channel,
        payment_ref=row.payment_ref,
        result=row.result,
        failure_reason=row.failure_reason,
        occurred_at=row.occurred_at,
        created_at=row.created_at,
    )
