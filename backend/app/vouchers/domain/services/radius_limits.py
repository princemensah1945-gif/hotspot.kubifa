"""Pure formatting helpers for RADIUS plan/limit attributes.

Kept in the Vouchers domain so both the provisioner and the FUP task format
values identically and can be unit-tested without a database.
"""

from __future__ import annotations

from app.shared.units import GIGABYTE_BYTES, GIGAWORD_BYTES


def format_rate_limit(
    upload_speed_mbps: int,
    download_speed_mbps: int,
    *,
    burst_enabled: bool = False,
    burst_upload_mbps: int | None = None,
    burst_download_mbps: int | None = None,
    burst_threshold_upload_mbps: int | None = None,
    burst_threshold_download_mbps: int | None = None,
    burst_time_seconds: int | None = None,
) -> str:
    """Return the MikroTik-Rate-Limit value for a voucher/plan snapshot."""
    base = f"{upload_speed_mbps}M/{download_speed_mbps}M"
    if not burst_enabled:
        return base

    burst_up = burst_upload_mbps or upload_speed_mbps
    burst_down = burst_download_mbps or download_speed_mbps
    thresh_up = burst_threshold_upload_mbps or upload_speed_mbps
    thresh_down = burst_threshold_download_mbps or download_speed_mbps
    burst_time = burst_time_seconds or 0
    return (
        f"{base} {burst_up}M/{burst_down}M "
        f"{thresh_up}M/{thresh_down}M {burst_time}/{burst_time}"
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


def data_cap_attributes(data_limit_gb: int | None) -> list[tuple[str, str]]:
    """Return RADIUS (attribute, value) pairs for a plan's full data cap."""
    if data_limit_gb is None:
        return []
    return total_limit_attributes(int(data_limit_gb) * GIGABYTE_BYTES)
