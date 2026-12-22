"""Read live hotspot active state from the branch router."""

from __future__ import annotations

import re
from typing import Any

from app.vouchers.domain.value_objects.mac_address import MacAddress

_DURATION_PART = re.compile(r"(\d+)([wdhms])")
_UNIT_SECONDS = {"w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1}


class RouterLiveSessionProvider:
    """Query `/ip/hotspot/active` on the branch router for one MAC."""

    def __init__(self, devices: Any, adapter_factory: Any) -> None:
        self._devices = devices
        self._adapters = adapter_factory

    def read(self, branch_id: int, mac_address: str) -> dict[str, Any]:
        wanted = _normalise_mac(mac_address)
        reachable = False
        routers, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        for router in routers:
            adapter = self._adapters(router)
            try:
                adapter.open()
                rows = adapter.list_active_sessions()
                reachable = True
            except Exception:  # noqa: BLE001 - fall back to another router
                continue
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
            for row in rows:
                if not isinstance(row, dict):
                    continue
                if _normalise_mac(_row_value(row, "mac-address", "mac_address", "caller-id")) != wanted:
                    continue
                uptime = _parse_duration(
                    _row_value(row, "uptime", "session-time-left")
                )
                return {
                    "reachable": True,
                    "active": True,
                    "uptime_seconds": uptime,
                    "bytes_in": _as_int(_row_value(row, "bytes-in", "bytes_in")),
                    "bytes_out": _as_int(_row_value(row, "bytes-out", "bytes_out")),
                    "address": _row_value(row, "address", "framedipaddress", "ip"),
                }
        return {"reachable": reachable, "active": False}


def _row_value(row: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        if row.get(key) is not None:
            return str(row[key])
    return None


def _normalise_mac(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(MacAddress(value.strip()))
    except Exception:  # noqa: BLE001
        return value.strip().replace("-", ":").upper()


def _parse_duration(value: str | None) -> int:
    if not value:
        return 0
    if value.strip().isdigit():
        return int(value.strip())
    total = 0
    for amount, unit in _DURATION_PART.findall(value.lower()):
        total += int(amount) * _UNIT_SECONDS[unit]
    return total


def _as_int(value: str | int | None) -> int:
    try:
        return int(str(value).strip()) if value is not None else 0
    except (TypeError, ValueError):
        return 0
