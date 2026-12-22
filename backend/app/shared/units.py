"""Shared byte/GB constants used by plan limits and RADIUS attributes."""

from __future__ import annotations

GIGABYTE_BYTES = 1_073_741_824
# RADIUS 32-bit counters wrap at 2^32 = 4 GiB ("gigawords").
GIGAWORD_BYTES = 4 * GIGABYTE_BYTES


def gb_to_bytes(value_gb: int | None) -> int | None:
    """Convert whole gigabytes to bytes; None stays unlimited."""
    if value_gb is None:
        return None
    return int(value_gb) * GIGABYTE_BYTES
