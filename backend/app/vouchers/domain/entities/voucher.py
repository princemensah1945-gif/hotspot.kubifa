"""Voucher entities and the voucher state machine."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from app.vouchers.domain.exceptions import VoucherError
from app.vouchers.domain.value_objects.mac_address import MacAddress
from app.vouchers.domain.value_objects.voucher_code import VoucherCode


class VoucherStatus(StrEnum):
    UNUSED = "UNUSED"
    LOCKED = "LOCKED"
    USED = "USED"
    VOID = "VOID"


class BillingCycle(StrEnum):
    """Voucher-local copy of the plan cycle (bounded-context isolation)."""

    HOURS = "HOURS"
    DAYS = "DAYS"

    @property
    def hours_per_unit(self) -> int:
        return 1 if self is BillingCycle.HOURS else 24


# The only legal transitions. Everything else is rejected by the domain.
_ALLOWED_TRANSITIONS: dict[VoucherStatus, frozenset[VoucherStatus]] = {
    VoucherStatus.UNUSED: frozenset({VoucherStatus.LOCKED, VoucherStatus.VOID}),
    VoucherStatus.LOCKED: frozenset(
        {VoucherStatus.USED, VoucherStatus.UNUSED, VoucherStatus.VOID}
    ),
    VoucherStatus.USED: frozenset(),
    VoucherStatus.VOID: frozenset(),
}


@dataclass(slots=True)
class Voucher:
    """A redeemable access code.

    The technical limits below are a *snapshot* taken when the voucher is
    generated. Later plan edits must never change them.
    """

    id: int | None
    code: VoucherCode
    branch_id: int
    plan_id: int
    status: VoucherStatus
    billing_cycle: BillingCycle | str
    duration: int
    upload_speed_mbps: int
    download_speed_mbps: int
    max_devices: int
    batch_id: int | None = None
    # MAC currently authorized for this voucher (None until first redemption).
    active_mac: MacAddress | None = None
    locked_at: datetime | None = None
    used_at: datetime | None = None
    voided_at: datetime | None = None
    expires_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if isinstance(self.code, str):
            self.code = VoucherCode(self.code)
        if isinstance(self.status, str):
            self.status = VoucherStatus(self.status)
        try:
            self.billing_cycle = BillingCycle(str(self.billing_cycle).upper())
        except ValueError as exc:  # pragma: no cover - defensive
            raise VoucherError("Voucher billing cycle must be HOURS or DAYS.") from exc
        if isinstance(self.active_mac, str):
            self.active_mac = MacAddress(self.active_mac)
        if self.branch_id < 1:
            raise VoucherError("A voucher must belong to a branch.")
        if self.duration < 1:
            raise VoucherError("Voucher duration must be at least 1.")
        if self.upload_speed_mbps <= 0 or self.download_speed_mbps <= 0:
            raise VoucherError("Voucher speeds must be greater than zero.")
        if self.max_devices < 1:
            raise VoucherError("Voucher max devices must be at least 1.")

    # ------------------------------------------------------------ behaviour --
    def can_transition_to(self, target: VoucherStatus) -> bool:
        return target in _ALLOWED_TRANSITIONS[self.status]

    def ensure_transition(self, target: VoucherStatus) -> None:
        if not self.can_transition_to(target):
            raise VoucherError(
                f"Illegal voucher transition {self.status.value} -> {target.value}."
            )

    def expiry_from(self, start: datetime) -> datetime:
        if self.billing_cycle is BillingCycle.HOURS:
            return start + timedelta(hours=self.duration)
        return start + timedelta(days=self.duration)

    @property
    def duration_seconds(self) -> int:
        return self.duration * self.billing_cycle.hours_per_unit * 3600

    @property
    def hidden_username(self) -> str:
        """RADIUS authorization key: the last block of the voucher code."""
        return self.code.hidden_username

    @property
    def radius_group(self) -> str:
        """Group name derived from the snapshot.

        Encoding the limits in the name keeps already-generated vouchers on
        their original profile even if the plan is edited later.
        """
        return (
            f"plan{self.plan_id}-{self.upload_speed_mbps}m-"
            f"{self.download_speed_mbps}m-{self.max_devices}d"
        )
