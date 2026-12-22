"""VoucherCode value object.

Codes use the fixed shape ``XXXX-XXXX-XXXXX`` (13 alphanumeric characters).
The full code is the public short code; RADIUS provisioning derives a separate
long username/password pair from it. Codes are stored canonically without
separators and displayed in 4-character groups.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from re import compile as re_compile

from app.vouchers.domain.exceptions import VoucherCodeInvalid

# Ambiguous glyphs (0/O, 1/I/L) are excluded from generated codes.
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
_BASE_LENGTH = 8
_USERNAME_LENGTH = 5
# XXXX-XXXX-XXXXX -> 4 + 4 + 5 alphanumeric characters.
_DEFAULT_LENGTH = _BASE_LENGTH + _USERNAME_LENGTH
_MIN_LENGTH = _DEFAULT_LENGTH
_MAX_LENGTH = 32
_NOISE = re_compile(r"[^A-Za-z0-9]")


def _clean(value: str) -> str:
    return _NOISE.sub("", str(value or "")).upper()


@dataclass(frozen=True, slots=True)
class VoucherCode:
    value: str

    def __post_init__(self) -> None:
        cleaned = _clean(self.value)
        if not _MIN_LENGTH <= len(cleaned) <= _MAX_LENGTH:
            raise VoucherCodeInvalid(
                f"Voucher code must be between {_MIN_LENGTH} and "
                f"{_MAX_LENGTH} alphanumeric characters."
            )
        object.__setattr__(self, "value", cleaned)

    @classmethod
    def generate(cls, *, length: int = _DEFAULT_LENGTH) -> "VoucherCode":
        """Generate a random code; the default is the canonical 17 chars."""
        if not _MIN_LENGTH <= length <= _MAX_LENGTH:
            raise VoucherCodeInvalid("Voucher code length is outside the allowed range.")
        return cls("".join(secrets.choice(_ALPHABET) for _ in range(length)))

    @classmethod
    def extract_hidden_username(cls, value: str) -> str:
        """Backward-compatible helper; the full code is now the short code."""
        cleaned = _clean(value)
        if len(cleaned) < _MIN_LENGTH:
            raise VoucherCodeInvalid("Voucher code is too short.")
        return cleaned

    @property
    def hidden_username(self) -> str:
        """Legacy alias; RADIUS uses the long credential in Voucher."""
        return self.value

    @property
    def formatted(self) -> str:
        """`K7Q29F3MABCDE` -> `K7Q2-9F3M-ABCDE`."""
        if len(self.value) > _BASE_LENGTH:
            base = "-".join(
                self.value[index : index + 4]
                for index in range(0, _BASE_LENGTH, 4)
            )
            return f"{base}-{self.value[_BASE_LENGTH:]}"
        return "-".join(
            self.value[index : index + 4] for index in range(0, len(self.value), 4)
        )

    @property
    def masked(self) -> str:
        """Safe representation for logs (last four characters only)."""
        visible = self.value[-4:]
        return f"{'*' * max(0, len(self.value) - 4)}{visible}"

    def __str__(self) -> str:
        return self.value
