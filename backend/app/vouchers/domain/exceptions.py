"""Expected failures raised by the Vouchers context."""

from __future__ import annotations

from datetime import datetime

from app.shared.exceptions import AppError


class VoucherError(AppError):
    """Base class for voucher failures."""

    code = "voucher_error"
    http_status = 400
    default_message = "Voucher request could not be processed."


class VoucherNotFound(VoucherError):
    code = "voucher_not_found"
    http_status = 404
    default_message = "Voucher not found."


class VoucherCodeInvalid(VoucherError):
    code = "invalid_voucher_code"
    default_message = "Voucher code is not valid."


class InvalidMacAddress(VoucherError):
    code = "invalid_mac_address"
    default_message = "MAC address must contain 12 hexadecimal characters."


class VoucherVoided(VoucherError):
    code = "voucher_voided"
    http_status = 409
    default_message = "This voucher has been voided."


class VoucherAlreadyUsed(VoucherError):
    code = "voucher_already_used"
    http_status = 409
    default_message = "This voucher has already been used."


class VoucherExpired(VoucherError):
    """The paid window of a USED voucher has closed; a new code is needed."""

    code = "voucher_expired"
    http_status = 409
    default_message = "This voucher has expired."

    def __init__(self, expires_at: datetime | None = None) -> None:
        message = (
            f"This voucher expired on {expires_at:%d %b %Y %H:%M} UTC."
            if expires_at is not None
            else None
        )
        super().__init__(message)


class VoucherDataExhausted(VoucherError):
    """The voucher's data cap has been fully used."""

    code = "voucher_data_exhausted"
    http_status = 409
    default_message = "This voucher's data cap has been used up."


class VoucherLocked(VoucherError):
    code = "voucher_locked"
    http_status = 409
    default_message = "This voucher is being redeemed. Please try again shortly."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message, headers={"Retry-After": "5"})


class VoucherMacMismatch(VoucherError):
    code = "voucher_mac_mismatch"
    http_status = 400
    default_message = "This voucher is already bound to another device."


class VoucherInUse(VoucherError):
    code = "voucher_in_use"
    http_status = 409
    default_message = "This voucher is currently active on another device."


class VoucherSwitchRequired(VoucherInUse):
    """At capacity: the customer must explicitly confirm a switch."""

    code = "voucher_switch_required"
    http_status = 409
    default_message = "This voucher is currently in use on another device."

    def __init__(
        self,
        message: str | None = None,
        *,
        max_devices: int = 1,
        active_devices: int = 1,
        cooldown_seconds: int = 0,
    ) -> None:
        super().__init__(
            message,
            extra={
                "max_devices": int(max_devices),
                "active_devices": int(active_devices),
                "cooldown_seconds": max(0, int(cooldown_seconds)),
            },
        )


class VoucherSwitchSecretRequired(VoucherError):
    code = "switch_secret_required"
    http_status = 403
    default_message = "A Switch Secret is required to switch this voucher to another device."


class VoucherSwitchSecretInvalid(VoucherError):
    code = "invalid_switch_secret"
    http_status = 403
    default_message = "The Switch Secret is incorrect."


class VoucherSwitchSecretLocked(VoucherError):
    code = "switch_secret_locked"
    http_status = 429
    default_message = (
        "Too many incorrect Switch Secret attempts. Please try again later."
    )

    def __init__(self, retry_after: int) -> None:
        retry_after = max(1, int(retry_after))
        super().__init__(
            headers={"Retry-After": str(retry_after)},
            extra={
                "retry_after": retry_after,
                "cooldown_seconds": retry_after,
            },
        )


class VoucherTrialNotSwitchable(VoucherError):
    code = "voucher_trial_not_switchable"
    http_status = 403
    default_message = "Free trial vouchers cannot be switched to another device."


class VoucherDeviceNotVerified(VoucherError):
    code = "device_not_verified"
    http_status = 403
    default_message = "This device could not be verified on the branch hotspot network."


class VoucherSwitchCooldown(VoucherError):
    code = "switch_cooldown"
    http_status = 429
    default_message = "Please wait before switching this voucher again."

    def __init__(self, retry_after: int) -> None:
        retry_after = max(1, int(retry_after))
        super().__init__(
            headers={"Retry-After": str(retry_after)},
            extra={
                "retry_after": retry_after,
                "cooldown_seconds": retry_after,
            },
        )


class VoucherSwitchConflict(VoucherError):
    code = "switch_conflict"
    http_status = 409
    default_message = "A switch for this voucher is already in progress. Please try again."


class VoucherRouterUnavailable(VoucherError):
    code = "router_unreachable"
    http_status = 503
    default_message = "The branch router could not be reached to verify this device. Please try again."


class VoucherNotVoidable(VoucherError):
    code = "voucher_not_voidable"
    http_status = 409
    default_message = "Only unused or currently locked vouchers can be voided."


class TrialAlreadyClaimed(VoucherError):
    code = "trial_already_claimed"
    http_status = 409
    default_message = (
        "This free trial has already been claimed with this phone or device."
    )


class TrialPhoneRequired(VoucherError):
    code = "trial_phone_required"
    http_status = 422
    default_message = "A valid phone number is required to redeem this voucher."


class TrialPhoneNotVerified(VoucherError):
    code = "trial_phone_not_verified"
    http_status = 403
    default_message = "Verify the phone number with the SMS OTP before claiming the free trial."


class TrialDeviceNotVerified(VoucherError):
    code = "trial_device_not_verified"
    http_status = 403
    default_message = "This device could not be verified on the branch hotspot router."


class TrialDailyCapReached(VoucherError):
    code = "trial_daily_cap_reached"
    http_status = 429
    default_message = "The daily free-trial limit for this branch has been reached."


class NoVoucherAvailable(VoucherError):
    code = "no_voucher_available"
    http_status = 503
    default_message = "No voucher is currently available for this plan."


class VouchersSoldOut(VoucherError):
    code = "vouchers_sold_out"
    http_status = 409
    default_message = "No vouchers are available for this plan right now."


class InvalidBatchRequest(VoucherError):
    code = "invalid_batch_request"
    default_message = "Batch quantity is outside the allowed range."


class ProvisioningFailed(VoucherError):
    code = "provisioning_failed"
    http_status = 503
    default_message = "Could not activate the voucher. Please try again."


class PaymentGatewayError(VoucherError):
    code = "payment_gateway_error"
    http_status = 503
    default_message = "The payment provider is currently unavailable."


class InvalidWebhookPayload(VoucherError):
    code = "invalid_webhook_payload"
    http_status = 400
    default_message = "The payment webhook payload is invalid."


class InvalidWebhookSignature(VoucherError):
    code = "invalid_webhook_signature"
    http_status = 401
    default_message = "The payment webhook signature is invalid."
