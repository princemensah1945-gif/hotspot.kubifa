"""Verify that a trial MAC is actually present on a branch router."""

from __future__ import annotations

from typing import Any

from app.devices.domain.exceptions import DeviceError
from app.vouchers.domain.value_objects.mac_address import MacAddress


class RouterMacVerifier:
    """Check leases, ARP and active hotspot sessions on the branch router."""

    def __init__(self, devices: Any, adapter_factory: Any) -> None:
        self._devices = devices
        self._adapters = adapter_factory

    def verify(self, *, branch_id: int, mac: MacAddress) -> bool:
        routers, _ = self._devices.list(
            branch_id=branch_id,
            status=None,
            search=None,
            offset=0,
            limit=50,
        )
        wanted = str(mac).upper()
        for router in routers:
            adapter = self._adapters(router)
            try:
                adapter.open()
                rows = [
                    *adapter.list_dhcp_leases(),
                    *adapter.list_arp(),
                    *adapter.list_active_sessions(),
                ]
                list_hosts = getattr(adapter, "list_hotspot_hosts", None)
                if callable(list_hosts):
                    rows.extend(list_hosts())
            except DeviceError:
                continue
            except Exception:  # noqa: BLE001 - one bad router must not hide another
                continue
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
            if any(_row_mac(row) == wanted for row in rows):
                return True
        return False


def _row_mac(row: dict[str, Any] | None) -> str | None:
    if not isinstance(row, dict):
        return None
    raw = (
        row.get("mac-address")
        or row.get("mac_address")
        or row.get("caller-id")
        or row.get("calling-station-id")
    )
    if not raw:
        return None
    cleaned = str(raw).strip().replace("-", ":").replace(".", ":").upper()
    try:
        return str(MacAddress(cleaned))
    except Exception:  # noqa: BLE001
        return None
