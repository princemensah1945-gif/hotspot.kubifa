"""Money value object: always GHS, always exact (minor units)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.finance.domain.exceptions import InvalidAmount, UnsupportedCurrency

GHS = "GHS"
_CENTS = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class Money:
    """An immutable GHS amount stored in pesewas (minor units)."""

    amount_minor: int
    currency: str = GHS

    def __post_init__(self) -> None:
        currency = (self.currency or "").strip().upper()
        if currency != GHS:
            raise UnsupportedCurrency(
                f"Finance only supports {GHS}; got {self.currency!r}."
            )
        if not isinstance(self.amount_minor, int) or self.amount_minor < 0:
            raise InvalidAmount("Amount must be a non-negative integer in pesewas.")
        object.__setattr__(self, "currency", currency)

    @classmethod
    def from_minor(cls, amount_minor: int) -> "Money":
        return cls(amount_minor=amount_minor)

    @classmethod
    def from_ghs(cls, value: Decimal | str | int) -> "Money":
        """Parse a decimal GHS value (``"15.50"``) into pesewas."""
        try:
            decimal_value = Decimal(str(value))
        except (InvalidOperation, ValueError) as exc:
            raise InvalidAmount(f"{value!r} is not a valid amount.") from exc
        if decimal_value < 0:
            raise InvalidAmount("Amount cannot be negative.")
        return cls(
            amount_minor=int(
                (decimal_value * 100).quantize(_CENTS, rounding=ROUND_HALF_UP)
            )
        )

    @property
    def amount_ghs(self) -> Decimal:
        return (Decimal(self.amount_minor) / 100).quantize(_CENTS)

    def __str__(self) -> str:
        return f"{self.currency} {self.amount_ghs}"
