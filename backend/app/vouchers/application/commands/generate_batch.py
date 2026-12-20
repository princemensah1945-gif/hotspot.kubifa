"""GenerateBatch use case.

The plan is read exactly once, at generation time. Duration and the technical
limits are copied onto every voucher so later plan edits cannot change them.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.plans.domain.exceptions import PlanInactive, PlanNotFound
from app.plans.domain.repositories.plan_repository import PlanRepository
from app.vouchers.application.dto import VoucherBatchDTO, VoucherDTO
from app.vouchers.domain.entities.voucher import (
    BillingCycle as VoucherBillingCycle,
)
from app.vouchers.domain.entities.voucher import Voucher, VoucherStatus
from app.vouchers.domain.entities.voucher_batch import VoucherBatch
from app.vouchers.domain.exceptions import InvalidBatchRequest
from app.vouchers.domain.repositories.voucher_repository import VoucherRepository
from app.vouchers.domain.value_objects.voucher_code import VoucherCode


@dataclass(frozen=True, slots=True)
class GenerateBatchCommand:
    plan_id: int
    quantity: int
    batch_name: str | None = None
    created_by: str | None = None


class GenerateBatchHandler:
    def __init__(
        self,
        *,
        plans: PlanRepository,
        vouchers: VoucherRepository,
        max_quantity: int = 5000,
    ) -> None:
        self._plans = plans
        self._vouchers = vouchers
        self._max_quantity = max(1, max_quantity)

    def handle(self, command: GenerateBatchCommand) -> VoucherBatchDTO:
        if not 1 <= command.quantity <= self._max_quantity:
            raise InvalidBatchRequest(
                f"Quantity must be between 1 and {self._max_quantity}."
            )

        plan = self._plans.get(command.plan_id)
        if plan is None:
            raise PlanNotFound()
        if not plan.is_active:
            raise PlanInactive()
        if plan.id is None:  # pragma: no cover - guaranteed by the repository
            raise PlanNotFound()

        batch = VoucherBatch(
            id=None,
            branch_id=plan.branch_id,
            plan_id=plan.id,
            quantity=command.quantity,
            name=command.batch_name,
            created_by=command.created_by,
        )
        vouchers = [
            Voucher(
                id=None,
                code=code,
                branch_id=plan.branch_id,
                plan_id=plan.id,
                status=VoucherStatus.UNUSED,
                billing_cycle=VoucherBillingCycle(plan.billing_cycle.value),
                duration=plan.duration,
                upload_speed_mbps=plan.upload_speed_mbps,
                download_speed_mbps=plan.download_speed_mbps,
                max_devices=plan.max_devices,
                batch_id=None,
            )
            for code in self._unique_codes(command.quantity)
        ]

        saved_batch, saved_vouchers = self._vouchers.add_batch(batch, vouchers)
        return VoucherBatchDTO(
            batch_id=saved_batch.id,  # type: ignore[arg-type]
            branch_id=saved_batch.branch_id,
            plan_id=saved_batch.plan_id,
            quantity=saved_batch.quantity,
            name=saved_batch.name,
            created_by=saved_batch.created_by,
            vouchers=[VoucherDTO.from_entity(voucher) for voucher in saved_vouchers],
        )

    def _unique_codes(self, quantity: int) -> list[VoucherCode]:
        # The last five characters are the RADIUS username and must be unique
        # across every voucher, not merely within this batch.
        codes: dict[str, VoucherCode] = {}
        while len(codes) < quantity:
            code = VoucherCode.generate()
            if code.hidden_username in codes:
                continue
            if self._vouchers.hidden_username_exists(code.hidden_username):
                continue
            codes[code.hidden_username] = code
        return list(codes.values())
