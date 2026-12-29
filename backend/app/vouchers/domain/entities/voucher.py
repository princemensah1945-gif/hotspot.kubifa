"""Voucher entities and the voucher state machine."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

from app.shared.bandwidth import mbps_token
from app.shared.units import gb_to_bytes
from app.vouchers.domain.exceptions import VoucherError
from app.vouchers.domain.services.radius_limits import (
    data_cap_attributes,
    format_rate_limit,
    total_limit_attributes,
)
from app.vouchers.domain.value_objects.mac_address import MacAddress
from app.vouchers.domain.value_objects.switch_secret import (
    generate_switch_secret,
)
from app.vouchers.domain.value_objects.voucher_code import VoucherCode


class VoucherStatus(StrEnum):
    UNUSED = "UNUSED"
    LOCKED = "LOCKED"
    USED = "USED"
    #: Redeemed and currently bound to a live, router-verified session.
    IN_USE = "IN_USE"
    VOID = "VOID"
    EXPIRED = "EXPIRED"


TRIAL_POLICIES = frozenset({"CHARGE", "CUT_OFF", "RUN_DOWN"})


class BillingCycle(StrEnum):
    """Voucher-local copy of the plan cycle (bounded-context isolation)."""

    HOURS = "HOURS"
    DAYS = "DAYS"

    @property
    def hours_per_unit(self) -> int:
        return 1 if self is BillingCycle.HOURS else 24


class PlanType(StrEnum):
    """Voucher-local copy of the commercial plan type."""

    PAID = "PAID"
    FREE_TRIAL = "FREE_TRIAL"


# The only legal transitions. Everything else is rejected by the domain.
#
# IN_USE and USED are two live states of a redeemed voucher: IN_USE means the
# device has a verified active session on the router, USED means the voucher is
# still valid but the user is offline (a reconnect returns it to IN_USE).
# EXPIRED is terminal.
_ALLOWED_TRANSITIONS: dict[VoucherStatus, frozenset[VoucherStatus]] = {
    VoucherStatus.UNUSED: frozenset({VoucherStatus.LOCKED, VoucherStatus.VOID}),
    VoucherStatus.LOCKED: frozenset(
        {
            VoucherStatus.IN_USE,
            VoucherStatus.USED,
            VoucherStatus.UNUSED,
            VoucherStatus.VOID,
        }
    ),
    VoucherStatus.USED: frozenset({VoucherStatus.IN_USE, VoucherStatus.EXPIRED}),
    VoucherStatus.IN_USE: frozenset({VoucherStatus.USED, VoucherStatus.EXPIRED}),
    VoucherStatus.EXPIRED: frozenset(),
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
    upload_speed_mbps: float
    download_speed_mbps: float
    max_devices: int
    plan_type: PlanType | str = PlanType.PAID
    #: Calendar days the voucher stays usable after activation (hard expiry).
    expiry_days: int = 30
    after_trial_policy: str = "CUT_OFF"
    trial_expires_at: datetime | None = None
    deactivated_at: datetime | None = None
    radius_username: str | None = None
    radius_password: str | None = None
    idle_timeout_minutes: int | None = None
    #: Snapshot of the plan's decimal GB limit (e.g. 7.7). None = unlimited.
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
    fup_throttled_at: datetime | None = None
    batch_id: int | None = None
    # MAC currently authorized for this voucher (None until first redemption).
    active_mac: MacAddress | None = None
    locked_at: datetime | None = None
    used_at: datetime | None = None
    voided_at: datetime | None = None
    expires_at: datetime | None = None
    #: Durable timestamp of the last successful explicit device switch.
    last_switched_at: datetime | None = None
    #: Second factor for switching the voucher to a different device.
    switch_secret: str | None = field(default=None, repr=False)
    switch_secret_regenerated_at: datetime | None = None
    switch_failed_attempts: int = 0
    switch_locked_until: datetime | None = None
    #: Set once, when the voucher becomes terminally EXPIRED (retention clock).
    expired_at: datetime | None = None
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
        try:
            self.plan_type = PlanType(str(self.plan_type).upper())
        except ValueError as exc:  # pragma: no cover - defensive
            raise VoucherError("Voucher plan type must be PAID or FREE_TRIAL.") from exc
        self.after_trial_policy = str(
            self.after_trial_policy or "CUT_OFF"
        ).upper()
        if self.after_trial_policy not in TRIAL_POLICIES:
            raise VoucherError(
                "After-trial policy must be CHARGE, CUT_OFF or RUN_DOWN."
            )
        self.ensure_radius_credentials()
        if not self.switch_secret:
            self.switch_secret = generate_switch_secret()
        else:
            self.switch_secret = str(self.switch_secret).strip().upper()
        self.burst_enabled = bool(self.burst_enabled)
        self.fup_enabled = bool(self.fup_enabled)
        if isinstance(self.active_mac, str):
            self.active_mac = MacAddress(self.active_mac)
        if self.branch_id < 1:
            raise VoucherError("A voucher must belong to a branch.")
        if self.duration < 1:
            raise VoucherError("Voucher duration must be at least 1.")
        if int(self.expiry_days) < 1:
            raise VoucherError("Voucher hard expiry must be at least 1 day.")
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
        """Hard expiry: exactly the package duration from activation.

        This is the single source of truth for both paid and free vouchers -
        an hours package ends after that many hours, a days package after that
        many days. There is no separate calendar grace window.
        """
        if self.billing_cycle is BillingCycle.HOURS:
            return start + timedelta(hours=self.duration)
        return start + timedelta(days=self.duration)

    def hard_expiry_from(self, start: datetime) -> datetime:
        """Backwards-compatible alias of `expiry_from` (duration-based)."""
        return self.expiry_from(start)

    @property
    def duration_seconds(self) -> int:
        return self.duration * self.billing_cycle.hours_per_unit * 3600

    def ensure_radius_credentials(self) -> tuple[str, str]:
        """Return the long RADIUS username/password, generating once if needed."""
        if not self.radius_username:
            self.radius_username = (
                f"{self.code.value}-{secrets.token_hex(3).upper()}"
            )
        if not self.radius_password:
            self.radius_password = secrets.token_urlsafe(12)
        return self.radius_username, self.radius_password

    @property
    def hidden_username(self) -> str:
        """Legacy alias for the RADIUS username (never the 5-char block)."""
        return self.radius_username or self.code.value

    @property
    def idle_timeout_seconds(self) -> int | None:
        if self.idle_timeout_minutes is None:
            return None
        return self.idle_timeout_minutes * 60

    @property
    def rate_limit(self) -> str:
        """MikroTik-Rate-Limit value, including burst or FUP throttling."""
        if (
            self.fup_enabled
            and self.fup_throttled_at is not None
            and self.fup_reduced_upload_mbps is not None
            and self.fup_reduced_download_mbps is not None
        ):
            return format_rate_limit(
                self.fup_reduced_upload_mbps,
                self.fup_reduced_download_mbps,
            )
        return format_rate_limit(
            self.upload_speed_mbps,
            self.download_speed_mbps,
            burst_enabled=self.burst_enabled,
            burst_upload_mbps=self.burst_upload_mbps,
            burst_download_mbps=self.burst_download_mbps,
            burst_threshold_upload_mbps=self.burst_threshold_upload_mbps,
            burst_threshold_download_mbps=self.burst_threshold_download_mbps,
            burst_time_seconds=self.burst_time_seconds,
        )

    @property
    def data_limit_bytes(self) -> int | None:
        """Absolute byte cap for the voucher (None = unlimited)."""
        return gb_to_bytes(self.data_limit_gb)

    @property
    def data_cap_radius_attributes(self) -> list[tuple[str, str]]:
        return data_cap_attributes(self.data_limit_gb)

    def remaining_data_cap_bytes(self, used_bytes: int) -> int | None:
        """Remaining byte allowance after already-accounted/live usage."""
        cap = self.data_limit_bytes
        if cap is None:
            return None
        return max(0, cap - max(0, int(used_bytes)))

    def data_cap_radius_attributes_for(
        self, remaining_bytes: int | None
    ) -> list[tuple[str, str]]:
        """RADIUS total-limit attributes for the *remaining* allowance.

        Never re-advertise the full cap on reconnect/reprovision: the router
        must stop the device at whatever bytes are still owed to it.
        """
        if self.data_limit_gb is None:
            return []
        if remaining_bytes is None:
            return data_cap_attributes(self.data_limit_gb)
        # RouterOS treats 0 as "unlimited" for some limit properties, so an
        # exhausted cap is advertised as a 1-byte allowance instead.
        return total_limit_attributes(max(1, int(remaining_bytes)))

    @property
    def has_extended_limits(self) -> bool:
        return any(
            (
                self.idle_timeout_minutes is not None,
                self.data_limit_gb is not None,
                self.burst_enabled,
                self.fup_enabled,
            )
        )

    @property
    def radius_group(self) -> str:
        """Group name derived from the snapshot.

        Encoding the limits in the name keeps already-generated vouchers on
        their original profile even if the plan is edited later. Legacy
        snapshots keep the original group name so existing RADIUS rows do not
        change; extended limits append a short deterministic suffix.
        """
        base = (
            f"plan{self.plan_id}-{mbps_token(self.upload_speed_mbps)}m-"
            f"{mbps_token(self.download_speed_mbps)}m-{self.max_devices}d"
        )
        if not self.has_extended_limits:
            return base
        signature = "|".join(
            str(value)
            for value in (
                self.plan_type.value,
                self.idle_timeout_minutes,
                self.data_limit_gb,
                self.burst_enabled,
                self.burst_multiplier,
                self.burst_upload_mbps,
                self.burst_download_mbps,
                self.burst_threshold_upload_mbps,
                self.burst_threshold_download_mbps,
                self.burst_time_seconds,
                self.fup_enabled,
                self.fup_trigger_gb,
                self.fup_reduced_upload_mbps,
                self.fup_reduced_download_mbps,
            )
        )
        digest = hashlib.sha1(signature.encode("utf-8")).hexdigest()[:8]
        return f"{base}-{digest}"
