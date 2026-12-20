"""Voucher repository port."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from app.vouchers.domain.entities.voucher import Voucher, VoucherStatus
from app.vouchers.domain.entities.voucher_batch import VoucherBatch


class VoucherRepository(Protocol):
    """Persistence port.

    The `claim_*` methods must be *atomic*: a single conditional UPDATE
    (`WHERE status = 'UNUSED'`) or a `SELECT ... FOR UPDATE SKIP LOCKED`
    followed by an UPDATE in the same transaction. Two concurrent redemptions
    must never claim the same row.
    """

    def add_batch(
        self, batch: VoucherBatch, vouchers: list[Voucher]
    ) -> tuple[VoucherBatch, list[Voucher]]:
        """Persist a batch and its vouchers; returns them with ids."""
        ...

    def get(self, voucher_id: int) -> Voucher | None: ...

    def get_by_code(self, code: str) -> Voucher | None: ...

    def hidden_username_exists(self, hidden_username: str) -> bool:
        """Whether the RADIUS username is already used by another voucher."""
        ...

    def list(
        self,
        *,
        branch_id: int | None,
        plan_id: int | None,
        status: VoucherStatus | None,
        batch_id: int | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Voucher], int]: ...

    def list_for_export(
        self,
        *,
        branch_id: int | None,
        plan_id: int | None,
        status: VoucherStatus | None,
        batch_id: int | None,
        limit: int,
    ) -> list[Voucher]: ...

    def batch_names(self, batch_ids: set[int]) -> dict[int, str]:
        """Return the name of each requested batch (missing names omitted)."""
        ...

    def summary(self) -> dict[str, int]:
        """Count vouchers per status (UNUSED/LOCKED/USED/VOID)."""
        ...

    def count_available(self, plan_id: int) -> int:
        """Number of UNUSED vouchers for a plan (inventory check)."""
        ...

    def claim_by_code(
        self,
        *,
        code: str,
        mac_address: str,
        locked_at: datetime,
        stale_before: datetime,
    ) -> Voucher | None:
        """Atomically claim one specific voucher, or return None."""
        ...

    def claim_next_unused(
        self,
        *,
        plan_id: int,
        mac_address: str,
        locked_at: datetime,
        stale_before: datetime,
    ) -> Voucher | None:
        """Atomically claim any available voucher for a plan, or return None."""
        ...

    def mark_used(
        self, voucher_id: int, *, activated_at: datetime, expires_at: datetime
    ) -> Voucher:
        """Transition LOCKED -> USED."""
        ...

    def release_lock(self, voucher_id: int) -> None:
        """Transition LOCKED -> UNUSED (rollback of a failed provisioning)."""
        ...

    def rebind_active_mac(
        self, voucher_id: int, *, active_mac: str, at: datetime
    ) -> Voucher:
        """Point a USED voucher at a new device after a successful CoA kick."""
        ...

    def void(self, voucher_id: int, *, voided_at: datetime) -> Voucher:
        """Transition UNUSED/LOCKED -> VOID."""
        ...
