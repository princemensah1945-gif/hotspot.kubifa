"""VoucherCode value object.

Codes use the fixed shape ``XXXX-XXXX-XXXX-YYYYY``: twelve random characters
followed by a five-character *hidden username*. The username is what RADIUS
authorizes; the customer only ever types the full code and the backend extracts
the last block.

Codes are stored canonically (uppercase alphanumerics, no separators) and are
only *displayed* in 4-character groups. Users may type the separators back in;
they are stripped before validation.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from re import compile as re_compile

from app.vouchers.domain.exceptions import VoucherCodeInvalid

# Ambiguous glyphs (0/O, 1/I/L) are excluded from generated codes.
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
_BASE_LENGTH = 12
_USERNAME_LENGTH = 5
# XXXX-XXXX-XXXX-YYYYY -> 12 + 5 alphanumeric characters.
_DEFAULT_LENGTH = _BASE_LENGTH + _USERNAME_LENGTH
_MIN_LENGTH = _USERNAME_LENGTH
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
        """Return the last block (the RADIUS username) from a full code.

        ``extract_hidden_username("YDA9-W3PT-XWX8-TTMM1") == "TTMM1"``.
        """
        cleaned = _clean(value)
        if len(cleaned) < _USERNAME_LENGTH:
            raise VoucherCodeInvalid("Voucher code is too short.")
        return cleaned[-_USERNAME_LENGTH:]

    @property
    def hidden_username(self) -> str:
        """The last five characters, used as the RADIUS authorization key."""
        return self.value[-_USERNAME_LENGTH:]

    @property
    def formatted(self) -> str:
        """`ABCD1234EFGH56789` -> `ABCD-1234-EFGH-56789`.

        The last five characters stay together: they are the hidden RADIUS
        username and must read as one block.
        """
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
