"""Application DTOs for the Vouchers context."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.vouchers.domain.entities.voucher import Voucher


@dataclass(frozen=True, slots=True)
class VoucherDTO:
    id: int
    code: str
    formatted_code: str
    hidden_username: str
    branch_id: int
    plan_id: int
    batch_id: int | None
    status: str
    mac_address: str | None
    batch_name: str | None
    locked_at: datetime | None
    used_at: datetime | None
    voided_at: datetime | None
    expires_at: datetime | None
    expiry_days: int
    created_at: datetime | None

    @classmethod
    def from_entity(
        cls, voucher: Voucher, batch_name: str | None = None
    ) -> "VoucherDTO":
        if voucher.id is None:
            raise ValueError("Voucher must be persisted before it can be returned.")
        return cls(
            id=voucher.id,
            code=voucher.code.value,
            formatted_code=voucher.code.formatted,
            hidden_username=voucher.hidden_username,
            branch_id=voucher.branch_id,
            plan_id=voucher.plan_id,
            batch_id=voucher.batch_id,
            status=voucher.status.value,
            mac_address=str(voucher.active_mac) if voucher.active_mac else None,
            batch_name=batch_name,
            locked_at=voucher.locked_at,
            used_at=voucher.used_at,
            voided_at=voucher.voided_at,
            expires_at=voucher.expires_at,
            expiry_days=voucher.expiry_days,
            created_at=voucher.created_at,
        )


@dataclass(frozen=True, slots=True)
class VoucherPage:
    items: list[VoucherDTO]
    total: int
    page: int
    page_size: int


@dataclass(frozen=True, slots=True)
class VoucherBatchDTO:
    batch_id: int
    branch_id: int
    plan_id: int
    quantity: int
    name: str | None
    created_by: str | None
    vouchers: list[VoucherDTO]
