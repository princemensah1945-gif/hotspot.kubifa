"""Create and verify a static DHCP reservation on a MikroTik router.

The 20-IP infrastructure pool is only a convention unless the router DHCP
server is told not to hand those addresses to clients. A synthetic locally
administered MAC is used as the reservation identity because infrastructure
devices currently carry only a static IP; the static lease occupies the IP and
prevents DHCP from assigning it to a customer phone.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import ip_address
from typing import TYPE_CHECKING, Any

from app.devices.application.router_ip_usage import (
    flag_true,
    normalise_router_ip,
    occupied_ips_from_rows,
)
from app.devices.domain.entities.device import Device
from app.devices.domain.exceptions import DeviceError

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory


@dataclass(frozen=True, slots=True)
class RouterLeaseReservation:
    ok: bool
    error: str | None = None
    conflict: bool = False
    lease_id: str | None = None
    mac_address: str | None = None


def reserve_router_static_ip(
    router: Device,
    adapter_factory: "AdapterFactory",
    *,
    address: str,
    comment: str,
    interface: str | None = None,
) -> RouterLeaseReservation:
    """Create a static DHCP lease and verify it is present on read-back."""
    adapter = adapter_factory(router)
    try:
        adapter.open()
        leases = adapter.list_dhcp_leases()
        arp_rows = adapter.list_arp()
        if address in occupied_ips_from_rows(leases, arp_rows):
            return RouterLeaseReservation(
                False,
                "That static IP is already in use by a DHCP lease or ARP "
                "entry on the router.",
                conflict=True,
            )

        servers = adapter.list_dhcp_servers()
        server = _select_dhcp_server(servers, interface)
        if server is None:
            return RouterLeaseReservation(
                False,
                "No enabled DHCP server was found for the hotspot interface; "
                "the static IP could not be reserved.",
            )

        reservation_mac = _reservation_mac(address)
        params = {
            "address": address,
            "mac-address": reservation_mac,
            "comment": comment,
        }
        server_name = str(server.get("name") or "").strip()
        if server_name:
            params["server"] = server_name

        adapter.add_dhcp_lease(params)
        verified = _find_reservation(
            adapter.list_dhcp_leases(), address=address, comment=comment
        )
        if verified is None:
            return RouterLeaseReservation(
                False,
                "The router did not confirm the static DHCP reservation after "
                "the write.",
            )
        if flag_true(verified.get("disabled")):
            return RouterLeaseReservation(
                False,
                "The router created the DHCP reservation but left it disabled.",
            )
        if flag_true(verified.get("dynamic")):
            return RouterLeaseReservation(
                False,
                "The router did not create a static DHCP reservation.",
            )
        lease_id = str(verified.get(".id") or verified.get("id") or "").strip()
        return RouterLeaseReservation(
            True,
            lease_id=lease_id or None,
            mac_address=reservation_mac,
        )
    except DeviceError as exc:
        return RouterLeaseReservation(False, str(exc) or type(exc).__name__)
    except Exception as exc:  # noqa: BLE001 - fail closed on router weirdness
        return RouterLeaseReservation(False, str(exc) or type(exc).__name__)
    finally:
        try:
            adapter.close()
        except Exception:  # noqa: BLE001 - closing must never mask a result
            pass


def release_router_static_ip(
    router: Device,
    adapter_factory: "AdapterFactory",
    *,
    address: str,
) -> bool:
    """Delete our own DHCP reservation for an infrastructure address."""
    adapter = adapter_factory(router)
    comments = {
        f"hotspot.kubifa-infra:{address}",
        f"kojo-infra:{address}",
    }
    try:
        adapter.open()
        for row in adapter.list_dhcp_leases():
            if not isinstance(row, dict):
                continue
            if normalise_router_ip(row.get("address")) != address:
                continue
            comment = str(row.get("comment") or "").strip()
            if comment not in comments:
                continue
            lease_id = str(row.get(".id") or row.get("id") or "").strip()
            if not lease_id:
                continue
            adapter.remove_dhcp_lease(lease_id)
            return True
    except Exception:  # noqa: BLE001 - reservation cleanup is best-effort
        return False
    finally:
        try:
            adapter.close()
        except Exception:  # noqa: BLE001 - closing must never mask a result
            pass
    return False


def _select_dhcp_server(
    servers: list[dict[str, Any]], interface: str | None
) -> dict[str, Any] | None:
    enabled = [
        row
        for row in servers
        if isinstance(row, dict)
        and not flag_true(row.get("disabled"))
        and not flag_true(row.get("invalid"))
    ]
    if interface:
        wanted = interface.strip()
        for row in enabled:
            if str(row.get("interface") or "").strip() == wanted:
                return row
    return enabled[0] if enabled else None


def _find_reservation(
    rows: list[dict[str, Any]], *, address: str, comment: str
) -> dict[str, Any] | None:
    candidates = [
        row
        for row in rows
        if isinstance(row, dict)
        and normalise_router_ip(row.get("address")) == address
    ]
    for row in candidates:
        if str(row.get("comment") or "").strip() == comment:
            return row
    return candidates[0] if candidates else None


def _reservation_mac(address: str) -> str:
    parsed = ip_address(address)
    octets = parsed.packed
    return "02:4B:" + ":".join(f"{octet:02X}" for octet in octets)
