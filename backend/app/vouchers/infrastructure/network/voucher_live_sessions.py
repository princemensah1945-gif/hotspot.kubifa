"""Router-authoritative live hotspot sessions for voucher devices.

The branch router is the source of truth for which MAC(s) are currently
online for a RADIUS username. Callers use this snapshot to reconcile DB
bindings, reject stale bindings, and decide whether a voucher is at its
device capacity before an explicit switch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.vouchers.domain.value_objects.mac_address import MacAddress

_DURATION_PART = re.compile(r"(\d+)([wdhms])")
_UNIT_SECONDS = {"w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1}


@dataclass(slots=True)
class VoucherLiveSession:
    mac_address: str | None
    username: str | None = None
    ip_address: str | None = None
    session_id: str | None = None
    router_id: int | None = None
    router_ip: str | None = None
    uptime_seconds: int = 0
    bytes_in: int = 0
    bytes_out: int = 0

    def as_reconcile_dict(self) -> dict[str, Any]:
        return {
            "mac_address": self.mac_address,
            "ip_address": self.ip_address,
            "router_id": self.router_id,
            "last_seen_at": None,
        }


@dataclass(slots=True)
class VoucherLiveSessionSnapshot:
    reachable: bool = False
    sessions: list[VoucherLiveSession] = field(default_factory=list)
    unreachable_routers: int = 0

    @property
    def active_macs(self) -> list[str]:
        seen: set[str] = set()
        ordered: list[str] = []
        for session in self.sessions:
            mac = (session.mac_address or "").upper()
            if not mac or mac in seen:
                continue
            seen.add(mac)
            ordered.append(mac)
        return ordered

    def has_mac(self, mac_address: str | None) -> bool:
        wanted = normalise_mac(mac_address)
        if not wanted:
            return False
        return any(
            normalise_mac(session.mac_address) == wanted
            for session in self.sessions
        )


class VoucherLiveSessionReader:
    """Read and filter `/ip/hotspot/active` across all branch routers."""

    def __init__(self, devices: Any, adapter_factory: Any) -> None:
        self._devices = devices
        self._adapters = adapter_factory

    def read(
        self,
        branch_id: int,
        username: str | None = None,
        mac_address: str | None = None,
    ) -> VoucherLiveSessionSnapshot:
        wanted_user = (username or "").strip().lower()
        wanted_mac = normalise_mac(mac_address)
        try:
            routers, _ = self._devices.list(
                branch_id=branch_id,
                status=None,
                search=None,
                offset=0,
                limit=50,
            )
        except Exception:  # noqa: BLE001 - router listing failure is unreachable
            return VoucherLiveSessionSnapshot(reachable=False)

        reachable = False
        unreachable = 0
        sessions: list[VoucherLiveSession] = []
        for router in routers or ():
            adapter = self._adapters(router)
            try:
                adapter.open()
                rows = adapter.list_active_sessions()
            except Exception:  # noqa: BLE001 - try other branch routers
                unreachable += 1
                continue
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
            reachable = True
            for row in rows or ():
                if not isinstance(row, dict):
                    continue
                row_user = _row_value(
                    row, "user", "username", "user-name", "name"
                )
                row_mac = normalise_mac(
                    _row_value(
                        row,
                        "mac-address",
                        "mac_address",
                        "caller-id",
                        "calling-station-id",
                    )
                )
                if wanted_user:
                    matches = (row_user or "").strip().lower() == wanted_user
                elif wanted_mac:
                    matches = row_mac == wanted_mac
                else:
                    matches = False
                if not matches:
                    continue
                sessions.append(
                    VoucherLiveSession(
                        mac_address=row_mac or None,
                        username=row_user,
                        ip_address=_row_value(
                            row,
                            "address",
                            "framedipaddress",
                            "ip",
                            "framed-ip-address",
                        ),
                        session_id=_row_value(row, ".id", "id"),
                        router_id=getattr(router, "id", None),
                        router_ip=getattr(router, "host_ip", None)
                        or getattr(router, "ip_address", None),
                        uptime_seconds=_parse_duration(
                            _row_value(row, "uptime", "session-time-left")
                        ),
                        bytes_in=_as_int(
                            _row_value(row, "bytes-in", "bytes_in")
                        ),
                        bytes_out=_as_int(
                            _row_value(row, "bytes-out", "bytes_out")
                        ),
                    )
                )
        return VoucherLiveSessionSnapshot(
            reachable=reachable,
            sessions=sessions,
            unreachable_routers=unreachable,
        )


def normalise_mac(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(MacAddress(str(value).strip()))
    except Exception:  # noqa: BLE001
        return str(value).strip().replace("-", ":").upper()


def _row_value(row: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = row.get(key)
        if value is not None and str(value).strip() != "":
            return str(value)
    return None


def _parse_duration(value: str | None) -> int:
    if not value:
        return 0
    if value.strip().isdigit():
        return int(value.strip())
    total = 0
    for amount, unit in _DURATION_PART.findall(value.lower()):
        total += int(amount) * _UNIT_SECONDS[unit]
    return total


def _as_int(value: Any) -> int:
    try:
        return int(str(value).strip()) if value is not None else 0
    except (TypeError, ValueError):
        return 0
