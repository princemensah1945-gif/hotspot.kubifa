"""Resolve the router hotspot login URL a hotspot client can actually reach.

`device.host_ip` is the management / WireGuard address (e.g. ``10.100.0.2``),
which is not reachable from the hotspot VLANs. A logged-in-future client can
only reach the router address on the interface it is attached to, so we find
the client's IP on the router (DHCP lease, ARP or active hotspot session) and
pick the router address on the matching subnet - the gateway of the hotspot
server.

Runs at handoff time, when the client just came through the portal, so the
router always has a lease/ARP entry for its MAC.
"""

from __future__ import annotations

import logging
from ipaddress import IPv4Network, ip_address, ip_network
from typing import Any

from app.vouchers.domain.value_objects.mac_address import MacAddress

logger = logging.getLogger(__name__)

_IP_KEYS = ("address", "active-address", "framedipaddress")
_MAC_KEYS = (
    "mac-address",
    "mac_address",
    "active-mac-address",
    "caller-id",
    "calling-station-id",
)


def resolve_router_login_url(
    *,
    branch: Any,
    mac_address: str,
    devices: Any,
    adapter_factory: Any,
) -> str | None:
    """Return ``http://<gateway>/login`` reachable from the client's subnet."""
    if branch is None or not getattr(branch, "is_active", False):
        return None
    routers = _routers(devices, getattr(branch, "id", None))
    fallback: str | None = None
    for router in routers:
        fallback = fallback or _fallback_address(router)
        url = _login_url_for_router(router, mac_address, adapter_factory)
        if url:
            return url
    if fallback:
        return f"http://{fallback}/login"
    return None


def _routers(devices: Any, branch_id: int | None) -> list[Any]:
    if branch_id is None:
        return []
    try:
        items, _ = devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
    except Exception:  # noqa: BLE001 - lookup is best effort
        return []
    return list(items or [])


def _login_url_for_router(
    router: Any, mac_address: str, adapter_factory: Any
) -> str | None:
    wanted = _normalise_mac(mac_address)
    if not wanted:
        return None
    adapter = adapter_factory(router)
    try:
        adapter.open()
        client_ip = _client_ip_for_mac(
            wanted,
            [
                *adapter.list_dhcp_leases(),
                *adapter.list_arp(),
                *adapter.list_active_sessions(),
            ],
        )
        if client_ip is None:
            return None
        addresses = adapter.list_ip_addresses()
    except Exception:  # noqa: BLE001 - one bad router must not hide another
        logger.warning(
            "Could not resolve hotspot login address for %s",
            mac_address,
            exc_info=True,
        )
        return None
    finally:
        try:
            adapter.close()
        except Exception:  # noqa: BLE001
            pass
    gateway = _gateway_for_client_ip(client_ip, addresses)
    return f"http://{gateway}/login" if gateway else None


def _client_ip_for_mac(
    wanted_mac: str, rows: list[dict[str, Any]]
) -> str | None:
    for row in rows:
        if not isinstance(row, dict):
            continue
        if _normalise_mac(_row_mac(row)) != wanted_mac:
            continue
        for key in _IP_KEYS:
            raw = str(row.get(key) or "").strip()
            if not raw:
                continue
            try:
                parsed = ip_address(raw.split("/", 1)[0])
            except ValueError:
                continue
            if parsed.is_private and not parsed.is_loopback:
                return str(parsed)
    return None


def _gateway_for_client_ip(
    client_ip: str, addresses: list[dict[str, Any]]
) -> str | None:
    try:
        parsed_client = ip_address(client_ip)
    except ValueError:
        return None
    for row in addresses:
        if not isinstance(row, dict):
            continue
        if _flag(row.get("disabled")) or _flag(row.get("invalid")):
            continue
        raw = str(row.get("address") or "").strip()
        if not raw:
            continue
        try:
            network = ip_network(raw, strict=False)
        except ValueError:
            continue
        if not isinstance(network, IPv4Network):
            continue
        if parsed_client not in network:
            continue
        gateway = raw.split("/", 1)[0].strip()
        try:
            parsed_gateway = ip_address(gateway)
        except ValueError:
            continue
        if parsed_gateway.is_private and not parsed_gateway.is_loopback:
            return str(parsed_gateway)
    return None


def _fallback_address(router: Any) -> str | None:
    for raw in getattr(router, "discovered_hotspot_addresses", None) or []:
        text = str(raw or "").strip()
        try:
            parsed = ip_address(text)
        except ValueError:
            continue
        if parsed.is_private and not parsed.is_loopback:
            return str(parsed)
    return None


def _row_mac(row: dict[str, Any]) -> Any:
    for key in _MAC_KEYS:
        raw = row.get(key)
        if raw:
            return raw
    return None


def _normalise_mac(raw: Any) -> str | None:
    text = str(raw or "").strip().replace("-", ":").replace(".", ":").upper()
    if not text:
        return None
    try:
        return str(MacAddress(text))
    except Exception:  # noqa: BLE001
        cleaned = "".join(ch for ch in text if ch in "0123456789ABCDEF")
        if len(cleaned) != 12:
            return None
        return ":".join(cleaned[i : i + 2] for i in range(0, 12, 2))


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "yes", "1"}
