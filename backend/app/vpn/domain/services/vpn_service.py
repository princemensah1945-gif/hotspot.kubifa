"""Pure VPN rules: handshake -> status, and tunnel address allocation.

No I/O here, so the 180-second rule and the IP planning are unit-testable
without Docker, MySQL or a router.
"""

from __future__ import annotations

import ipaddress
from datetime import datetime, timezone

from app.vpn.domain.entities.vpn_peer import CONNECTED, DISCONNECTED


def _as_utc(value: datetime) -> datetime:
    """Treat naive datetimes as UTC (MariaDB/MySQL DATETIME has no zone)."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def status_from_handshake(
    last_handshake: datetime | None,
    *,
    timeout_seconds: int,
    now: datetime | None = None,
) -> str:
    """CONNECTED when the last handshake is fresh, DISCONNECTED otherwise."""
    if last_handshake is None:
        return DISCONNECTED
    moment = now or datetime.now(timezone.utc)
    age = (moment - _as_utc(last_handshake)).total_seconds()
    return CONNECTED if age <= max(1, timeout_seconds) else DISCONNECTED


def handshake_age_seconds(
    last_handshake: datetime | None, *, now: datetime | None = None
) -> int | None:
    """Age in seconds, or None when the peer never handshaked."""
    if last_handshake is None:
        return None
    moment = now or datetime.now(timezone.utc)
    return max(0, int((moment - _as_utc(last_handshake)).total_seconds()))


def normalize_subnet(subnet: str) -> ipaddress.IPv4Network:
    """Parse the tunnel subnet (e.g. `10.100.0.0/24`)."""
    try:
        return ipaddress.IPv4Network((subnet or "").strip(), strict=False)
    except ValueError as exc:
        raise ValueError(f"Invalid VPN subnet: {subnet!r}") from exc


def next_free_ip(subnet: str, used: set[str]) -> str:
    """First host address in `subnet` that no peer owns yet.

    The hub normally allocates the address; this is the deterministic fallback
    (and the guard that keeps two routers from ever sharing a tunnel IP).
    """
    network = normalize_subnet(subnet)
    taken = {str(ipaddress.ip_address(item)) for item in used if item}
    # .0 is the network, .1 is reserved for the hub itself.
    reserved = {str(network.network_address), str(network.network_address + 1)}
    for host in network.hosts():
        candidate = str(host)
        if candidate in taken or candidate in reserved:
            continue
        return candidate
    raise ValueError("The VPN subnet has no free addresses left.")
