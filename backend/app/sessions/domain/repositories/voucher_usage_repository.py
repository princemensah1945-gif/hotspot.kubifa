"""Persistence port for the canonical voucher-usage snapshot."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from app.sessions.domain.entities.voucher_usage import VoucherUsageSnapshot


class VoucherUsageRepository(Protocol):
    def read(self, voucher_id: int) -> VoucherUsageSnapshot | None:
        """Return the snapshot for one voucher, or None if it does not exist."""
        ...

    def read_many(
        self, voucher_ids: Sequence[int]
    ) -> dict[int, VoucherUsageSnapshot]:
        """Batch variant: voucher id -> snapshot for every existing id."""
        ...
