"""Read live FUP usage from the branch router's `/ip/hotspot/active`."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class FupLiveUsage:
    reachable: bool
    active: bool
    device_ip: str | None = None
    bytes_in: int = 0
    bytes_out: int = 0
    address: str | None = None
    mac_address: str | None = None

    @property
    def total_bytes(self) -> int:
        return self.bytes_in + self.bytes_out


class RouterFupLiveUsageReader:
    """Find the currently active session for a voucher username and its NAS."""

    def __init__(self, devices: Any, adapter_factory: Any) -> None:
        self._devices = devices
        self._adapters = adapter_factory

    def read(
        self,
        *,
        branch_id: int,
        username: str,
        mac_address: str | None = None,
        device_ip: str | None = None,
    ) -> FupLiveUsage:
        routers, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        if device_ip:
            preferred = [
                router
                for router in routers
                if str(getattr(router, "host_ip", "")) == str(device_ip)
            ]
            routers = preferred or routers

        reachable = False
        best: FupLiveUsage | None = None
        for router in routers:
            adapter = self._adapters(router)
            try:
                adapter.open()
                rows = adapter.list_active_sessions()
                reachable = True
            except Exception:  # noqa: BLE001 - try the remaining branch routers
                logger.warning(
                    "FUP live counter read failed on router %s",
                    getattr(router, "host_ip", "?"),
                    exc_info=True,
                )
                continue
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
            for row in rows or []:
                if not isinstance(row, dict):
                    continue
                if not _matches(row, username=username, mac_address=mac_address):
                    continue
                bytes_in = _as_int(
                    _row_value(row, "bytes-in", "bytes_in", "acctinputoctets")
                )
                bytes_out = _as_int(
                    _row_value(row, "bytes-out", "bytes_out", "acctoutputoctets")
                )
                candidate = FupLiveUsage(
                    reachable=True,
                    active=True,
                    device_ip=str(getattr(router, "host_ip", "")) or None,
                    bytes_in=bytes_in,
                    bytes_out=bytes_out,
                    address=_row_value(
                        row, "address", "framedipaddress", "ip"
                    ),
                    mac_address=_row_value(
                        row, "mac-address", "mac_address", "caller-id"
                    ),
                )
                if best is None or candidate.total_bytes > best.total_bytes:
                    best = candidate
        return best or FupLiveUsage(reachable=reachable, active=False)


def _matches(
    row: dict[str, Any], *, username: str, mac_address: str | None
) -> bool:
    for key in ("user", "username", "name"):
        if str(row.get(key) or "").strip() == username:
            return True
    if mac_address:
        wanted = _norm_mac(mac_address)
        for key in ("mac-address", "mac_address", "caller-id", "calling-station-id"):
            if _norm_mac(row.get(key)) == wanted:
                return True
    return False


def _row_value(row: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        if row.get(key) is not None:
            return str(row[key])
    return None


def _as_int(value: Any) -> int:
    try:
        return int(str(value).strip()) if value is not None else 0
    except (TypeError, ValueError):
        return 0


def _norm_mac(value: Any) -> str:
    return str(value or "").replace("-", ":").strip().upper()
