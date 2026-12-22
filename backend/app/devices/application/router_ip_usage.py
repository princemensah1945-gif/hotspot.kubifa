"""Router-side IP occupancy checks for the reserved infrastructure pool.

The portal's database only knows about infrastructure devices it created. A
customer phone may already hold a DHCP lease or appear in the router's ARP
table for an address inside the reserved block. Both sources must be queried
from the MikroTik before an address is shown as available or accepted.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import ip_address
from typing import TYPE_CHECKING, Any

from app.devices.domain.entities.device import Device
from app.devices.domain.exceptions import DeviceError

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory


@dataclass(frozen=True, slots=True)
class RouterIpUsage:
    occupied: frozenset[str]
    error: str | None = None


def discover_router_occupied_ips(
    router: Device, adapter_factory: "AdapterFactory"
) -> RouterIpUsage:
    """Read DHCP leases and ARP entries from the router and return addresses."""
    adapter = adapter_factory(router)
    try:
        adapter.open()
        leases = adapter.list_dhcp_leases()
        arp_rows = adapter.list_arp()
    except DeviceError as exc:
        return RouterIpUsage(frozenset(), str(exc) or type(exc).__name__)
    except Exception as exc:  # noqa: BLE001 - caller decides to fail closed
        return RouterIpUsage(frozenset(), str(exc) or type(exc).__name__)
    finally:
        try:
            adapter.close()
        except Exception:  # noqa: BLE001 - closing must never mask a result
            pass

    return RouterIpUsage(
        frozenset(occupied_ips_from_rows(leases, arp_rows)), None
    )


def occupied_ips_from_rows(
    leases: Any, arp_rows: Any
) -> set[str]:
    occupied: set[str] = set()
    for rows in (leases, arp_rows):
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            if _flag(row.get("disabled")):
                continue
            address = _normalise_ip(row.get("address"))
            if address:
                occupied.add(address)
    return occupied


def normalise_router_ip(value: Any) -> str | None:
    return _normalise_ip(value)


def flag_true(value: Any) -> bool:
    return _flag(value)


def _normalise_ip(value: Any) -> str | None:
    raw = str(value or "").strip().split("/", 1)[0]
    if not raw:
        return None
    try:
        parsed = ip_address(raw)
    except ValueError:
        return None
    return str(parsed) if parsed.version == 4 else None


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "yes", "1"}
