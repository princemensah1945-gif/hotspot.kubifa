"""GetActiveSessions query - live hotspot sessions read from the router.

Read-only by design: this never writes to the database and never changes the
device status. A router that cannot be reached raises `DeviceConnectError`,
which the HTTP layer maps to 504 so the dashboard can offer "retry".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable

from app.devices.application.dto import ActiveSessionsDTO, HotspotSessionDTO
from app.devices.domain.exceptions import DeviceNotFound
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.sessions.domain.entities.live_session import normalise_mac
from app.sessions.domain.repositories.session_repository import (
    SessionRepository,
    VoucherLookup,
)
from app.sessions.domain.services.usage import usage_totals
from app.shared.clock import utcnow

if TYPE_CHECKING:  # typing only - keeps the domain/infrastructure edge thin
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory


@dataclass(frozen=True, slots=True)
class GetActiveSessionsQuery:
    device_id: int


class GetActiveSessionsHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        adapter_factory: "AdapterFactory",
        sessions: SessionRepository | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._devices = device_repository
        self._adapter_factory = adapter_factory
        self._sessions = sessions
        self._clock = clock

    def handle(self, query: GetActiveSessionsQuery) -> ActiveSessionsDTO:
        device = self._devices.get(query.device_id)
        if device is None:
            raise DeviceNotFound()

        adapter = self._adapter_factory(device)
        try:
            adapter.open()
            rows = adapter.list_active_sessions()
        finally:
            try:
                adapter.close()
            except Exception:  # noqa: BLE001 - closing must never mask the result
                pass

        macs = [
            mac
            for mac in (_str_or_none(row.get("mac-address")) for row in rows)
            if mac
        ]
        lookups = (
            self._sessions.find_vouchers_by_macs(macs)
            if self._sessions is not None and macs
            else {}
        )
        sessions = [_to_session(row, lookups) for row in rows]
        return ActiveSessionsDTO(
            device_id=device.id or query.device_id,
            host_ip=device.host_ip,
            fetched_at=self._clock(),
            total=len(sessions),
            sessions=sessions,
        )


def _to_session(
    row: dict[str, Any], lookups: dict[str, VoucherLookup]
) -> HotspotSessionDTO:
    mac_address = _str_or_none(row.get("mac-address"))
    canonical_mac = normalise_mac(mac_address)
    lookup = lookups.get(canonical_mac) if canonical_mac else None
    live_in = _int_or_none(row.get("bytes-in")) or 0
    live_out = _int_or_none(row.get("bytes-out")) or 0
    snapshot = lookup.usage_snapshot if lookup else None
    if snapshot is not None:
        live_by_mac: dict[str, tuple[int, int]] = {}
        if canonical_mac:
            live_by_mac[canonical_mac] = (
                max(0, live_in),
                max(0, live_out),
            )
        totals = usage_totals(
            snapshot,
            current_mac=canonical_mac,
            live_by_mac=live_by_mac,
        )
        data_used_in = totals.bytes_in
        data_used_out = totals.bytes_out
    else:
        completed_in = int(lookup.used_bytes_in or 0) if lookup else 0
        completed_out = int(lookup.used_bytes_out or 0) if lookup else 0
        data_used_in = completed_in + max(0, live_in)
        data_used_out = completed_out + max(0, live_out)
    return HotspotSessionDTO(
        session_id=str(row.get("id") or row.get(".id") or ""),
        username=str(row.get("user") or row.get("username") or ""),
        ip_address=_str_or_none(row.get("address")),
        mac_address=mac_address,
        uptime=_str_or_none(row.get("uptime")),
        bytes_in=_int_or_none(row.get("bytes-in")),
        bytes_out=_int_or_none(row.get("bytes-out")),
        login_by=_str_or_none(row.get("login-by")),
        data_used_in=data_used_in,
        data_used_out=data_used_out,
        data_used_bytes=data_used_in + data_used_out,
    )


def _str_or_none(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _int_or_none(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None
