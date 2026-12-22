"""Router-side adapter for live sessions.

The session context needs three reads (`/ip/hotspot/active`,
`/ip/dhcp-server/lease`, `/ip/hotspot/ip-binding`) and two writes
(`/ip/hotspot/active/remove`, `/ip/hotspot/ip-binding`). This adapter wraps the
existing `MikroTikPort` so the transport (binary vs REST) stays behind the
devices context's factory.
"""

from __future__ import annotations

from typing import Any

from app.devices.domain.entities.device import Device
from app.devices.infrastructure.network.mikrotik_adapter import (
    AdapterFactory,
    MikroTikPort,
)
from app.sessions.domain.entities.live_session import (
    BINDING_TYPES,
    normalise_mac,
)
from app.sessions.domain.exceptions import InvalidMac
from app.sessions.domain.services.session_service import (
    RouterSnapshot,
    SessionRouterPort,
)

_COMMENT_PREFIX = "hotspot.kubifa Connect"


class MikroTikSessionAdapter:
    """Domain-shaped facade over the transport-specific `MikroTikPort`."""

    def __init__(self, inner: MikroTikPort) -> None:
        self._inner = inner

    def open(self) -> None:
        self._inner.open()

    def close(self) -> None:
        self._inner.close()

    def snapshot(self) -> RouterSnapshot:
        return RouterSnapshot(
            active_sessions=self._inner.list_active_sessions(),
            leases=self._inner.list_dhcp_leases(),
            bindings=self._inner.list_ip_bindings(),
        )

    def kick(self, active_id: str) -> None:
        self._inner.remove_active_session(active_id)

    def set_binding(self, mac: str, binding_type: str) -> None:
        canonical = normalise_mac(mac)
        if canonical is None:
            raise InvalidMac()
        if binding_type not in BINDING_TYPES:
            raise ValueError(f"Unsupported binding type: {binding_type!r}")

        params = {
            "type": binding_type,
            "comment": f"{_COMMENT_PREFIX}: {binding_type}",
        }
        bindings = self._inner.list_ip_bindings()
        matching = [
            row
            for row in bindings
            if normalise_mac(_text(row.get("mac-address"))) == canonical
        ]
        if not matching:
            self._inner.add_ip_binding({"mac-address": canonical, **params})
            return

        # Update the first entry and drop duplicates from older applies.
        primary = matching[0]
        primary_id = _text(primary.get(".id"))
        if primary_id:
            self._inner.set_ip_binding(primary_id, params)
        for duplicate in matching[1:]:
            duplicate_id = _text(duplicate.get(".id"))
            if duplicate_id:
                self._inner.remove_ip_binding(duplicate_id)


class MikroTikSessionAdapterFactory:
    """Turns a `Device` into an openable session adapter."""

    def __init__(self, inner: AdapterFactory) -> None:
        self._inner = inner

    def __call__(self, device: Device) -> MikroTikSessionAdapter:
        return MikroTikSessionAdapter(self._inner(device))


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
