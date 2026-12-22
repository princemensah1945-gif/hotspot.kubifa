"""E.164 phone normalisation for trial identity."""

from __future__ import annotations

import re

from app.vouchers.domain.exceptions import VoucherError

_DIGITS = re.compile(r"\D+")


def normalise_phone_e164(value: str | None, *, default_country: str = "+233") -> str:
    """Return a canonical E.164 number or raise a validation error."""
    raw = str(value or "").strip()
    if not raw:
        raise VoucherError("A phone number is required.")
    digits = _DIGITS.sub("", raw)
    if raw.startswith("+"):
        if not 8 <= len(digits) <= 15:
            raise VoucherError("Phone number must be valid E.164 format.")
        return f"+{digits}"
    if digits.startswith("00"):
        digits = digits[2:]
        if not 8 <= len(digits) <= 15:
            raise VoucherError("Phone number must be valid E.164 format.")
        return f"+{digits}"
    if digits.startswith("0") and len(digits) == 10:
        return f"{default_country}{digits[1:]}"
    if 9 <= len(digits) <= 15:
        return f"+{digits}"
    raise VoucherError("Phone number must be valid E.164 format.")
