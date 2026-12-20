"""Plan aggregate root.

A Plan is the *commercial* definition of an access bundle. Technical limits
are copied into each Voucher at generation time (see the vouchers context), so
editing a Plan never mutates vouchers that have already been generated.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from app.plans.domain.exceptions import InvalidPlan

_MAX_NAME_LENGTH = 128
_MAX_DURATION = 3650  # ten years; guards against accidental huge values


class BillingCycle(StrEnum):
    """How `duration` is interpreted."""

    HOURS = "HOURS"
    DAYS = "DAYS"

    @property
    def hours_per_unit(self) -> int:
        return 1 if self is BillingCycle.HOURS else 24


@dataclass(slots=True)
class Plan:
    """A purchasable access bundle.

    Money is stored in minor units (pesewas) as an integer: no floats ever
    touch a price.
    """

    id: int | None
    branch_id: int
    name: str
    price_minor: int
    billing_cycle: BillingCycle | str
    duration: int
    upload_speed_mbps: int
    download_speed_mbps: int
    max_devices: int = 1
    currency: str = "GHS"
    is_active: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.name = (self.name or "").strip()
        self.currency = (self.currency or "GHS").strip().upper()
        try:
            self.billing_cycle = BillingCycle(str(self.billing_cycle).upper())
        except ValueError as exc:  # pragma: no cover - defensive
            raise InvalidPlan("Billing cycle must be either HOURS or DAYS.") from exc
        self._validate()

    def _validate(self) -> None:
        if self.branch_id < 1:
            raise InvalidPlan("A plan must belong to a branch.")
        if not self.name:
            raise InvalidPlan("Plan name is required.")
        if len(self.name) > _MAX_NAME_LENGTH:
            raise InvalidPlan(f"Plan name must be at most {_MAX_NAME_LENGTH} characters.")
        if self.price_minor < 0:
            raise InvalidPlan("Price cannot be negative.")
        if len(self.currency) != 3 or not self.currency.isalpha():
            raise InvalidPlan("Currency must be a three-letter ISO code.")
        if not 1 <= self.duration <= _MAX_DURATION:
            raise InvalidPlan(f"Duration must be between 1 and {_MAX_DURATION}.")
        if self.upload_speed_mbps <= 0 or self.download_speed_mbps <= 0:
            raise InvalidPlan("Upload and download speeds must be greater than zero.")
        if self.max_devices < 1:
            raise InvalidPlan("Max devices must be at least 1.")

    # ------------------------------------------------------------ behaviour --
    def change(self, **changes: object) -> "Plan":
        """Return a validated copy with the supplied fields replaced."""
        return replace(self, **changes)

    def deactivate(self) -> None:
        self.is_active = False

    @property
    def duration_hours(self) -> int:
        return self.duration * self.billing_cycle.hours_per_unit

    @property
    def duration_seconds(self) -> int:
        return self.duration_hours * 3600
