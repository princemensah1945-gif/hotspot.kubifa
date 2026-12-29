"""Plan aggregate root.

A Plan is the *commercial* definition of an access bundle. Technical limits
are copied into each Voucher at generation time (see the vouchers context), so
editing a Plan never mutates vouchers that have already been generated.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from app.plans.domain.exceptions import InvalidPlan
from app.shared.units import GIGABYTE_BYTES, gb_to_bytes

_MAX_NAME_LENGTH = 128
_MAX_DURATION = 3650  # ten years; guards against accidental huge values
_MAX_IDLE_MINUTES = 10_080  # seven days
_MAX_DATA_GB = 1_000_000
_BURST_MULTIPLIERS = frozenset({2, 3, 5, 10})


class PlanType(StrEnum):
    """Commercial type of a plan."""

    PAID = "PAID"
    FREE_TRIAL = "FREE_TRIAL"


class TrialPolicy(StrEnum):
    """What happens when a free trial reaches `trial_expires_at`."""

    CHARGE = "CHARGE"
    CUT_OFF = "CUT_OFF"
    RUN_DOWN = "RUN_DOWN"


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
    upload_speed_mbps: float
    download_speed_mbps: float
    max_devices: int = 1
    #: Calendar days a voucher stays usable after activation (hard expiry).
    expiry_days: int = 30
    currency: str = "GHS"
    is_active: bool = True
    plan_type: PlanType | str = PlanType.PAID
    after_trial_policy: TrialPolicy | str = TrialPolicy.CUT_OFF
    trial_daily_cap: int = 50
    trial_cooldown_hours: int = 24
    idle_timeout_minutes: int | None = None
    #: Decimal GB limit (e.g. 7.7, 8.2). None = unlimited.
    data_limit_gb: float | None = None
    burst_enabled: bool = False
    burst_multiplier: int | None = None
    burst_upload_mbps: float | None = None
    burst_download_mbps: float | None = None
    burst_threshold_upload_mbps: float | None = None
    burst_threshold_download_mbps: float | None = None
    burst_time_seconds: int | None = None
    fup_enabled: bool = False
    fup_trigger_gb: int | None = None
    fup_reduced_upload_mbps: float | None = None
    fup_reduced_download_mbps: float | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.name = (self.name or "").strip()
        self.currency = (self.currency or "GHS").strip().upper()
        try:
            self.billing_cycle = BillingCycle(str(self.billing_cycle).upper())
        except ValueError as exc:  # pragma: no cover - defensive
            raise InvalidPlan("Billing cycle must be either HOURS or DAYS.") from exc
        try:
            self.plan_type = PlanType(str(self.plan_type).upper())
        except ValueError as exc:  # pragma: no cover - defensive
            raise InvalidPlan("Plan type must be either PAID or FREE_TRIAL.") from exc
        try:
            self.after_trial_policy = TrialPolicy(
                str(self.after_trial_policy or TrialPolicy.CUT_OFF).upper()
            )
        except ValueError as exc:
            raise InvalidPlan(
                "After-trial policy must be CHARGE, CUT_OFF or RUN_DOWN."
            ) from exc
        self.burst_enabled = bool(self.burst_enabled)
        self.fup_enabled = bool(self.fup_enabled)
        if self.plan_type is PlanType.FREE_TRIAL:
            self.price_minor = 0
        if not self.burst_enabled:
            self.burst_multiplier = None
            self.burst_upload_mbps = None
            self.burst_download_mbps = None
            self.burst_threshold_upload_mbps = None
            self.burst_threshold_download_mbps = None
            self.burst_time_seconds = None
        if not self.fup_enabled:
            self.fup_trigger_gb = None
            self.fup_reduced_upload_mbps = None
            self.fup_reduced_download_mbps = None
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
        if not 1 <= self.expiry_days <= _MAX_DURATION:
            raise InvalidPlan(
                f"Hard expiry must be between 1 and {_MAX_DURATION} days."
            )
        if self.upload_speed_mbps <= 0 or self.download_speed_mbps <= 0:
            raise InvalidPlan("Upload and download speeds must be greater than zero.")
        if self.max_devices < 1:
            raise InvalidPlan("Max devices must be at least 1.")
        if self.trial_daily_cap < 1:
            raise InvalidPlan("Trial daily cap must be at least 1.")
        if self.trial_cooldown_hours < 0:
            raise InvalidPlan("Trial cooldown hours cannot be negative.")
        if self.idle_timeout_minutes is not None and not (
            1 <= self.idle_timeout_minutes <= _MAX_IDLE_MINUTES
        ):
            raise InvalidPlan(
                f"Idle timeout must be between 1 and {_MAX_IDLE_MINUTES} minutes."
            )
        if self.data_limit_gb is not None:
            try:
                data_limit = Decimal(str(self.data_limit_gb))
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise InvalidPlan("Data limit must be a number.") from exc
            if not data_limit.is_finite() or not (0 < data_limit <= _MAX_DATA_GB):
                raise InvalidPlan(
                    f"Data limit must be greater than 0 and at most {_MAX_DATA_GB} GB."
                )
            if data_limit != data_limit.quantize(Decimal("0.01")):
                raise InvalidPlan(
                    "Data limit can have at most 2 decimal places."
                )
            self.data_limit_gb = float(data_limit)
        self._validate_burst()
        self._validate_fup()

    def _validate_burst(self) -> None:
        if not self.burst_enabled:
            return
        if self.burst_multiplier is not None:
            if self.burst_multiplier not in _BURST_MULTIPLIERS:
                raise InvalidPlan("Burst multiplier must be 2x, 3x, 5x or 10x.")
            self.burst_upload_mbps = (
                self.upload_speed_mbps * self.burst_multiplier
            )
            self.burst_download_mbps = (
                self.download_speed_mbps * self.burst_multiplier
            )
        if not self.burst_upload_mbps or self.burst_upload_mbps <= 0:
            raise InvalidPlan("Burst upload speed must be greater than 0 Mbps.")
        if not self.burst_download_mbps or self.burst_download_mbps <= 0:
            raise InvalidPlan("Burst download speed must be greater than 0 Mbps.")
        if not self.burst_threshold_upload_mbps or self.burst_threshold_upload_mbps <= 0:
            raise InvalidPlan("Burst threshold upload must be greater than 0 Mbps.")
        if not self.burst_threshold_download_mbps or self.burst_threshold_download_mbps <= 0:
            raise InvalidPlan("Burst threshold download must be greater than 0 Mbps.")
        if self.burst_threshold_upload_mbps > self.burst_upload_mbps:
            raise InvalidPlan("Burst threshold upload cannot exceed burst upload.")
        if self.burst_threshold_download_mbps > self.burst_download_mbps:
            raise InvalidPlan("Burst threshold download cannot exceed burst download.")
        if not self.burst_time_seconds or self.burst_time_seconds < 1:
            raise InvalidPlan("Burst time must be at least 1 second.")

    def _validate_fup(self) -> None:
        if not self.fup_enabled:
            return
        if self.data_limit_gb is not None:
            raise InvalidPlan(
                "FUP throttle is only available when the data limit is unlimited."
            )
        if not self.fup_trigger_gb or self.fup_trigger_gb < 1:
            raise InvalidPlan("FUP trigger must be at least 1 GB.")
        if not self.fup_reduced_upload_mbps or self.fup_reduced_upload_mbps <= 0:
            raise InvalidPlan("FUP reduced upload must be greater than 0 Mbps.")
        if not self.fup_reduced_download_mbps or self.fup_reduced_download_mbps <= 0:
            raise InvalidPlan("FUP reduced download must be greater than 0 Mbps.")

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

    @property
    def idle_timeout_seconds(self) -> int | None:
        if self.idle_timeout_minutes is None:
            return None
        return self.idle_timeout_minutes * 60

    @property
    def data_limit_bytes(self) -> int | None:
        return gb_to_bytes(self.data_limit_gb)

    @property
    def fup_trigger_bytes(self) -> int | None:
        if self.fup_trigger_gb is None:
            return None
        return self.fup_trigger_gb * GIGABYTE_BYTES
