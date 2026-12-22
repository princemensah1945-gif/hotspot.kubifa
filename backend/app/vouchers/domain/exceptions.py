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
