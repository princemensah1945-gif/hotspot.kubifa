"""VoucherBatch entity: one generation run for a plan."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(slots=True)
class VoucherBatch:
    id: int | None
    branch_id: int
    plan_id: int
    quantity: int
    name: str | None = None
    created_by: str | None = None
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.branch_id < 1:
            raise ValueError("A batch must belong to a branch.")
        if self.quantity < 1:
            raise ValueError("Batch quantity must be at least 1.")
        self.name = (self.name or "").strip() or None
