"""SQLAlchemy implementation of `VoucherRepository`.

Every claim is an atomic database operation; nothing here relies on a
read-then-write race staying benign.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.shared.clock import utcnow
from app.vouchers.domain.entities.voucher import BillingCycle, Voucher, VoucherStatus
from app.vouchers.domain.entities.voucher_batch import VoucherBatch
from app.vouchers.domain.exceptions import (
    VoucherLocked,
    VoucherNotFound,
    VoucherNotVoidable,
)
from app.vouchers.domain.value_objects.mac_address import MacAddress
from app.vouchers.domain.value_objects.voucher_code import VoucherCode
from app.vouchers.infrastructure.persistence.sqlalchemy.models import (
    VoucherBatchModel,
    VoucherModel,
)


class SqlAlchemyVoucherRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ----------------------------------------------------------- mutations --
    def add_batch(
        self, batch: VoucherBatch, vouchers: list[Voucher]
    ) -> tuple[VoucherBatch, list[Voucher]]:
        now = utcnow()
        batch_model = VoucherBatchModel(
            branch_id=batch.branch_id,
            plan_id=batch.plan_id,
            quantity=batch.quantity,
            name=batch.name,
            created_by=batch.created_by,
            created_at=now,
            updated_at=now,
        )
        self._session.add(batch_model)
        self._session.flush()

        batch.id = batch_model.id
        batch.created_at = now

        models = []
        for voucher in vouchers:
            voucher.batch_id = batch_model.id
            voucher.created_at = now
            voucher.updated_at = now
            models.append(
                VoucherModel(
                    branch_id=voucher.branch_id,
                    batch_id=batch_model.id,
                    plan_id=voucher.plan_id,
                    code=voucher.code.value,
                    hidden_username=voucher.hidden_username,
                    status=voucher.status,
                    mac_address=None,
                    billing_cycle=voucher.billing_cycle.value,
                    duration=voucher.duration,
                    upload_speed_mbps=voucher.upload_speed_mbps,
                    download_speed_mbps=voucher.download_speed_mbps,
                    max_devices=voucher.max_devices,
                    created_at=now,
                    updated_at=now,
                )
            )

        self._session.add_all(models)
        self._session.flush()
        for voucher, model in zip(vouchers, models, strict=True):
            voucher.id = model.id

        return batch, vouchers

    def mark_used(
        self, voucher_id: int, *, activated_at: datetime, expires_at: datetime
    ) -> Voucher:
        result = self._session.execute(
            update(VoucherModel)
            .where(
                VoucherModel.id == voucher_id,
                VoucherModel.status == VoucherStatus.LOCKED,
            )
            .values(
                status=VoucherStatus.USED,
                used_at=activated_at,
                expires_at=expires_at,
                updated_at=activated_at,
            )
        )
        if result.rowcount != 1:
            raise VoucherLocked("The voucher is no longer locked for activation.")
        return self._fresh(voucher_id)

    def release_lock(self, voucher_id: int) -> None:
        self._session.execute(
            update(VoucherModel)
            .where(
                VoucherModel.id == voucher_id,
                VoucherModel.status == VoucherStatus.LOCKED,
            )
            .values(
                status=VoucherStatus.UNUSED,
                mac_address=None,
                locked_at=None,
                updated_at=utcnow(),
            )
        )

    def rebind_active_mac(
        self, voucher_id: int, *, active_mac: str, at: datetime
    ) -> Voucher:
        result = self._session.execute(
            update(VoucherModel)
            .where(
                VoucherModel.id == voucher_id,
                VoucherModel.status == VoucherStatus.USED,
            )
            .values(mac_address=active_mac, updated_at=at)
        )
        if result.rowcount != 1:
            raise VoucherNotFound()
        return self._fresh(voucher_id)

    def void(self, voucher_id: int, *, voided_at: datetime) -> Voucher:
        result = self._session.execute(
            update(VoucherModel)
            .where(
                VoucherModel.id == voucher_id,
                VoucherModel.status.in_(
                    [VoucherStatus.UNUSED, VoucherStatus.LOCKED]
                ),
            )
            .values(
                status=VoucherStatus.VOID,
                voided_at=voided_at,
                updated_at=voided_at,
            )
        )
        if result.rowcount == 1:
            return self._fresh(voucher_id)

        existing = self._session.get(VoucherModel, voucher_id)
        if existing is None:
            raise VoucherNotFound()
        if existing.status == VoucherStatus.VOID:
            return _to_entity(existing)
        raise VoucherNotVoidable()

    # ------------------------------------------------------------- claims ---
    def claim_by_code(
        self,
        *,
        code: str,
        mac_address: str,
        locked_at: datetime,
        stale_before: datetime,
    ) -> Voucher | None:
        result = self._session.execute(
            update(VoucherModel)
            .where(
                VoucherModel.code == code,
                or_(
                    VoucherModel.status == VoucherStatus.UNUSED,
                    and_(
                        VoucherModel.status == VoucherStatus.LOCKED,
                        VoucherModel.locked_at < stale_before,
                    ),
                ),
                or_(
                    VoucherModel.mac_address.is_(None),
                    VoucherModel.mac_address == mac_address,
                ),
            )
            .values(
                status=VoucherStatus.LOCKED,
                mac_address=mac_address,
                locked_at=locked_at,
                updated_at=locked_at,
            )
        )
        if result.rowcount != 1:
            return None
        return self._fresh_by_code(code)

    def claim_next_unused(
        self,
        *,
        plan_id: int,
        mac_address: str,
        locked_at: datetime,
        stale_before: datetime,
    ) -> Voucher | None:
        model = self._session.execute(
            select(VoucherModel)
            .where(
                VoucherModel.plan_id == plan_id,
                or_(
                    VoucherModel.status == VoucherStatus.UNUSED,
                    and_(
                        VoucherModel.status == VoucherStatus.LOCKED,
                        VoucherModel.locked_at < stale_before,
                    ),
                ),
            )
            .order_by(VoucherModel.id.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()

        if model is None:
            return None

        model.status = VoucherStatus.LOCKED
        model.mac_address = mac_address
        model.locked_at = locked_at
        model.updated_at = locked_at
        self._session.flush()
        return _to_entity(model)

    # ------------------------------------------------------------ queries ---
    def get(self, voucher_id: int) -> Voucher | None:
        model = self._session.get(VoucherModel, voucher_id)
        return _to_entity(model) if model is not None else None

    def get_by_code(self, code: str) -> Voucher | None:
        model = self._session.execute(
            select(VoucherModel).where(VoucherModel.code == code)
        ).scalar_one_or_none()
        return _to_entity(model) if model is not None else None

    def hidden_username_exists(self, hidden_username: str) -> bool:
        return (
            self._session.execute(
                select(VoucherModel.id).where(
                    VoucherModel.hidden_username == hidden_username
                )
            ).scalar_one_or_none()
            is not None
        )

    def list(
        self,
        *,
        branch_id: int | None,
        plan_id: int | None,
        status: VoucherStatus | None,
        batch_id: int | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Voucher], int]:
        filters = _filters(
            branch_id=branch_id, plan_id=plan_id, status=status, batch_id=batch_id
        )
        total = self._session.execute(
            select(func.count()).select_from(VoucherModel).where(*filters)
        ).scalar_one()
        rows = (
            self._session.execute(
                select(VoucherModel)
                .where(*filters)
                .order_by(VoucherModel.id.desc())
                .offset(offset)
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows], int(total)

    def list_for_export(
        self,
        *,
        branch_id: int | None,
        plan_id: int | None,
        status: VoucherStatus | None,
        batch_id: int | None,
        limit: int,
    ) -> list[Voucher]:
        filters = _filters(
            branch_id=branch_id, plan_id=plan_id, status=status, batch_id=batch_id
        )
        rows = (
            self._session.execute(
                select(VoucherModel)
                .where(*filters)
                .order_by(VoucherModel.id.asc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows]

    def batch_names(self, batch_ids: set[int]) -> dict[int, str]:
        if not batch_ids:
            return {}
        rows = self._session.execute(
            select(VoucherBatchModel.id, VoucherBatchModel.name).where(
                VoucherBatchModel.id.in_(batch_ids)
            )
        ).all()
        return {int(batch_id): name for batch_id, name in rows if name}

    def summary(self) -> dict[str, int]:
        rows = self._session.execute(
            select(VoucherModel.status, func.count()).group_by(VoucherModel.status)
        ).all()
        counts = {str(status.value): int(count) for status, count in rows}
        return {
            "UNUSED": counts.get("UNUSED", 0),
            "LOCKED": counts.get("LOCKED", 0),
            "USED": counts.get("USED", 0),
            "VOID": counts.get("VOID", 0),
        }

    def count_available(self, plan_id: int) -> int:
        return int(
            self._session.execute(
                select(func.count())
                .select_from(VoucherModel)
                .where(
                    VoucherModel.plan_id == plan_id,
                    VoucherModel.status == VoucherStatus.UNUSED,
                )
            ).scalar_one()
        )

    # ------------------------------------------------------------ internal --
    def _fresh(self, voucher_id: int) -> Voucher:
        model = self._session.execute(
            select(VoucherModel)
            .where(VoucherModel.id == voucher_id)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if model is None:
            raise VoucherNotFound()
        return _to_entity(model)

    def _fresh_by_code(self, code: str) -> Voucher:
        model = self._session.execute(
            select(VoucherModel)
            .where(VoucherModel.code == code)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if model is None:
            raise VoucherNotFound()
        return _to_entity(model)


def _filters(
    *,
    branch_id: int | None,
    plan_id: int | None,
    status: VoucherStatus | None,
    batch_id: int | None,
) -> list[Any]:
    filters: list[Any] = []
    if branch_id is not None:
        filters.append(VoucherModel.branch_id == branch_id)
    if plan_id is not None:
        filters.append(VoucherModel.plan_id == plan_id)
    if status is not None:
        filters.append(VoucherModel.status == status)
    if batch_id is not None:
        filters.append(VoucherModel.batch_id == batch_id)
    return filters


def _to_entity(model: VoucherModel) -> Voucher:
    status = (
        model.status
        if isinstance(model.status, VoucherStatus)
        else VoucherStatus(str(model.status))
    )
    return Voucher(
        id=model.id,
        code=VoucherCode(model.code),
        branch_id=model.branch_id,
        plan_id=model.plan_id,
        status=status,
        billing_cycle=BillingCycle(model.billing_cycle),
        duration=model.duration,
        upload_speed_mbps=model.upload_speed_mbps,
        download_speed_mbps=model.download_speed_mbps,
        max_devices=model.max_devices,
        batch_id=model.batch_id,
        active_mac=(
            MacAddress(model.mac_address) if model.mac_address else None
        ),
        locked_at=model.locked_at,
        used_at=model.used_at,
        voided_at=model.voided_at,
        expires_at=model.expires_at,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )
