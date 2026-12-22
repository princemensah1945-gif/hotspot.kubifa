"""Helpers for resolving a branch's hotspot/VLAN subnets.

The router's `/ip/hotspot` servers are mapped to their interface CIDRs from
`/ip/address`. Pool validation prefers a live router discovery so a moved VLAN
cannot leave the portal offering addresses from an old snapshot. The
per-router `discovered_hotspot_subnets` snapshot is only a fallback when the
router cannot be read.
"""

from __future__ import annotations

from ipaddress import IPv4Address, IPv4Network, ip_address, ip_network
from typing import TYPE_CHECKING, Any

from app.devices.domain.entities.device import Device
from app.devices.domain.exceptions import DeviceError
from app.devices.domain.services.reserved_ip_pool import normalize_subnet

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory


def discover_hotspot_subnets(
    router: Device, adapter_factory: "AdapterFactory"
) -> list[dict[str, str]]:
    """Read `/ip/address` + `/ip/hotspot` and build one entry per hotspot VLAN."""
    rows, _error = _discover_hotspot_subnets_with_status(router, adapter_factory)
    return rows


def _discover_hotspot_subnets_with_status(
    router: Device, adapter_factory: "AdapterFactory"
) -> tuple[list[dict[str, str]], str | None]:
    address_rows: list[dict[str, Any]] = []
    hotspot_rows: list[dict[str, Any]] = []
    adapter = adapter_factory(router)
    try:
        adapter.open()
        address_rows = adapter.list_ip_addresses()
        hotspot_rows = adapter.list_hotspots()
    except DeviceError as exc:
        return [], str(exc) or type(exc).__name__
    except Exception as exc:  # noqa: BLE001 - discovery is best effort
        return [], str(exc) or type(exc).__name__
    finally:
        try:
            adapter.close()
        except Exception:  # noqa: BLE001 - closing must never mask a result
            pass

    interface_networks: dict[str, list[tuple[str, str]]] = {}
    for row in address_rows:
        if _flag(row.get("disabled")):
            continue
        interface = str((row or {}).get("interface") or "").strip()
        raw = str((row or {}).get("address") or "").strip()
        if not interface or not raw:
            continue
        try:
            network = ip_network(raw, strict=False)
        except ValueError:
            continue
        if not isinstance(network, IPv4Network) or network.prefixlen >= 31:
            continue
        host = raw.split("/", 1)[0].strip()
        try:
            gateway = str(ip_address(host))
        except ValueError:
            gateway = str(network.network_address + 1)
        interface_networks.setdefault(interface, []).append(
            (str(network), gateway)
        )

    subnets: dict[str, dict[str, str]] = {}
    for row in hotspot_rows:
        if _flag(row.get("disabled")) or _flag(row.get("invalid")):
            continue
        interface = str((row or {}).get("interface") or "").strip()
        server_name = str((row or {}).get("name") or "").strip()
        address = str((row or {}).get("address") or "").strip()
        candidates = interface_networks.get(interface, [])
        chosen: tuple[str, str] | None = None
        if candidates and address:
            try:
                parsed = ip_address(address.split("/", 1)[0])
            except ValueError:
                parsed = None
            if parsed is not None:
                for subnet, gateway in candidates:
                    if parsed in ip_network(subnet, strict=False):
                        chosen = (subnet, gateway)
                        break
        if chosen is None and candidates:
            chosen = candidates[0]
        if chosen is None:
            continue
        subnet, gateway = chosen
        entry = _normalise_entry(
            {
                "subnet": subnet,
                "gateway": gateway,
                "interface": interface,
                "server_name": server_name,
            }
        )
        if entry is not None and entry["subnet"] not in subnets:
            subnets[entry["subnet"]] = entry

    return (
        sorted(
            subnets.values(),
            key=lambda item: int(
                ip_network(item["subnet"], strict=False).network_address
            ),
        ),
        None,
    )


def resolve_branch_hotspot_subnets(
    router: Device | None,
    adapter_factory: "AdapterFactory",
    *,
    prefer_live: bool = True,
) -> list[dict[str, str]]:
    if router is None:
        return []
    stored: list[dict[str, str]] = []
    for raw in router.discovered_hotspot_subnets:
        entry = _normalise_entry(raw)
        if entry is not None and all(
            existing["subnet"] != entry["subnet"] for existing in stored
        ):
            stored.append(entry)

    if prefer_live:
        live, error = _discover_hotspot_subnets_with_status(
            router, adapter_factory
        )
        if error is None:
            # Live answer is authoritative, even when it is empty: a moved
            # VLAN must not fall back to an old snapshot.
            return live
        if stored:
            return stored
        return []
    return stored or discover_hotspot_subnets(router, adapter_factory)


def _normalise_entry(raw: Any) -> dict[str, str] | None:
    if not isinstance(raw, dict):
        return None
    try:
        network = normalize_subnet(str(raw.get("subnet") or ""))
    except DeviceError:
        return None
    gateway_raw = str(raw.get("gateway") or "").strip()
    gateway = ""
    if gateway_raw:
        try:
            parsed = ip_address(gateway_raw)
        except ValueError:
            parsed = None
        if (
            parsed is not None
            and parsed in network
            and parsed != network.network_address
            and parsed != network.broadcast_address
        ):
            gateway = str(parsed)
    if not gateway:
        gateway = str(network.network_address + 1)
    return {
        "subnet": str(network),
        "gateway": gateway,
        "interface": str(raw.get("interface") or "").strip(),
        "server_name": str(raw.get("server_name") or "").strip(),
    }


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "yes", "1"}

