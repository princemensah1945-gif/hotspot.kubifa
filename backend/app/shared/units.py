"""Shared byte/GB constants used by plan limits and RADIUS attributes."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

GIGABYTE_BYTES = 1_073_741_824
# RADIUS 32-bit counters wrap at 2^32 = 4 GiB ("gigawords").
GIGAWORD_BYTES = 4 * GIGABYTE_BYTES


def gb_to_bytes(value_gb: float | int | Decimal | str | None) -> int | None:
    """Convert gigabytes to bytes, preserving decimals (7.7 GB != 7 GB)."""
    if value_gb is None:
        return None
    try:
        gb = Decimal(str(value_gb))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not gb.is_finite() or gb <= 0:
        return None
    return int(gb * GIGABYTE_BYTES)
