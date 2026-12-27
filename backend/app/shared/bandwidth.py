"""Mbps helpers shared by plans, branches, vouchers and RADIUS/Queue formatting.

Speeds are stored in Mbps with up to two decimal places (e.g. 2.4, 1.2).
RouterOS accepts integer kbps/Mbps rates, so fractional Mbps values are emitted
as ``k`` (2.4 Mbps -> 2400k) while whole values keep the familiar ``5M`` form.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

_TWO_PLACES = Decimal("0.01")
_ONE = Decimal("1")
_THOUSAND = Decimal("1000")


def normalise_mbps(value: Any) -> float:
    """Round an Mbps value to two decimal places using decimal arithmetic."""
    amount = Decimal(str(value)).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
    return float(amount)


def mbps_token(value: Any) -> str:
    """Compact display/group-name token: 5 -> ``5``, 2.40 -> ``2.4``."""
    amount = Decimal(str(normalise_mbps(value)))
    if amount == amount.to_integral_value():
        return str(int(amount))
    return format(amount.normalize(), "f")


def router_rate(value: Any) -> str:
    """Format Mbps for RouterOS/RADIUS rate fields.

    Whole Mbps keeps ``5M``; fractional Mbps becomes integer kbps
    (2.4 -> ``2400k``) so RouterOS never has to parse a decimal suffix.
    """
    amount = Decimal(str(normalise_mbps(value)))
    if amount <= 0:
        return "0"
    if amount == amount.to_integral_value():
        return f"{int(amount)}M"
    kbps = (amount * _THOUSAND).quantize(_ONE, rounding=ROUND_HALF_UP)
    return f"{int(kbps)}k"
