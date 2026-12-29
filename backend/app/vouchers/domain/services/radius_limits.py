"""Pure formatting helpers for RADIUS plan/limit attributes.

Kept in the Vouchers domain so both the provisioner and the FUP task format
values identically and can be unit-tested without a database.
"""

from __future__ import annotations

from app.shared.bandwidth import router_rate
from app.shared.units import GIGAWORD_BYTES, gb_to_bytes


def format_rate_limit(
    upload_speed_mbps: float,
    download_speed_mbps: float,
    *,
    burst_enabled: bool = False,
    burst_upload_mbps: float | None = None,
    burst_download_mbps: float | None = None,
    burst_threshold_upload_mbps: float | None = None,
    burst_threshold_download_mbps: float | None = None,
    burst_time_seconds: int | None = None,
) -> str:
    """Return the MikroTik-Rate-Limit value for a voucher/plan snapshot."""
    base = f"{router_rate(upload_speed_mbps)}/{router_rate(download_speed_mbps)}"
    if not burst_enabled:
        return base

    burst_up = burst_upload_mbps or upload_speed_mbps
    burst_down = burst_download_mbps or download_speed_mbps
    thresh_up = burst_threshold_upload_mbps or upload_speed_mbps
    thresh_down = burst_threshold_download_mbps or download_speed_mbps
    burst_time = burst_time_seconds or 0
    return (
        f"{base} {router_rate(burst_up)}/{router_rate(burst_down)} "
        f"{router_rate(thresh_up)}/{router_rate(thresh_down)} "
        f"{burst_time}/{burst_time}"
    )


def hotspot_profile_name(max_devices: int) -> str:
    """RouterOS hotspot user-profile name for a per-voucher device limit."""
    return f"hotspot.kubifa-devices-{max(1, int(max_devices))}"


def total_limit_attributes(total_bytes: int | None) -> list[tuple[str, str]]:
    """Return RADIUS (attribute, value) pairs for a byte allowance."""
    if total_bytes is None or int(total_bytes) <= 0:
        return []

    value = int(total_bytes)
    if value < GIGAWORD_BYTES:
        return [("Mikrotik-Total-Limit", str(value))]

    return [
        (
            "Mikrotik-Total-Limit-Gigawords",
            str(value // GIGAWORD_BYTES),
        ),
        ("Mikrotik-Total-Limit", str(value % GIGAWORD_BYTES)),
    ]


def data_cap_attributes(
    data_limit_gb: float | int | None,
) -> list[tuple[str, str]]:
    """Return RADIUS (attribute, value) pairs for a plan's full data cap."""
    cap_bytes = gb_to_bytes(data_limit_gb)
    if cap_bytes is None:
        return []
    return total_limit_attributes(cap_bytes)


def remaining_data_cap_bytes(
    data_limit_gb: float | int | None, used_bytes: int
) -> int | None:
    """Bytes left on a capped plan, clamped at zero (None = unlimited)."""
    cap_bytes = gb_to_bytes(data_limit_gb)
    if cap_bytes is None:
        return None
    return max(0, cap_bytes - max(0, int(used_bytes)))
