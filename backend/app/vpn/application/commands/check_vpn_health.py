"""CheckVpnHealth - read handshakes from the hub and drive the Alerts context.

The hub is queried, never the routers: a router whose tunnel is down cannot be
asked anything, and the hub already knows the last handshake of every peer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Protocol

from app.alerts.domain.services.alert_service import AlertService
from app.vpn.application.dto import VpnHealthReport
from app.vpn.domain.entities.vpn_peer import CONNECTED, DISCONNECTED, HubClient
from app.vpn.domain.repositories.vpn_peer_repository import VpnPeerRepository
from app.vpn.domain.services.vpn_service import status_from_handshake

#: Alert source used for both raising and auto-resolving tunnel incidents.
SOURCE_VPN_TUNNEL = "VPN Tunnel Down"


class HubClientLister(Protocol):
    def list_clients(self) -> list[HubClient]: ...


@dataclass(frozen=True, slots=True)
class CheckVpnHealthCommand:
    timeout_seconds: int = 180


class CheckVpnHealthHandler:
    def __init__(
        self,
        *,
        peers: VpnPeerRepository,
        hub: HubClientLister,
        alerts: AlertService,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._peers = peers
        self._hub = hub
        self._alerts = alerts
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def handle(self, command: CheckVpnHealthCommand) -> VpnHealthReport:
        clients = {client.id: client for client in self._hub.list_clients()}
        now = self._clock()

        checked = connected = disconnected = raised = resolved = 0

        for peer in self._peers.list():
            if peer.id is None:
                continue
            checked += 1
            client = clients.get(peer.hub_client_id)
            handshake = client.latest_handshake if client else None

            status = status_from_handshake(
                handshake, timeout_seconds=command.timeout_seconds, now=now
            )
            was_connected = peer.status == CONNECTED

            self._peers.update_health(
                peer.id, status=status, last_handshake=handshake
            )

            if status == CONNECTED:
                connected += 1
                if not was_connected and peer.device_id is not None:
                    # Back up: clear the open incident for this device.
                    resolved += self._alerts.auto_resolve(
                        source=SOURCE_VPN_TUNNEL, device_id=peer.device_id
                    )
                continue

            disconnected += 1
            # A PENDING peer (no device yet, VPN-first onboarding) is not an
            # incident: the installer may still be on site. Status is recorded,
            # alerts start once the tunnel is bound to a device.
            if peer.device_id is None:
                continue
            if was_connected or peer.status == "UNKNOWN":
                self._alerts.create_or_dedup(
                    severity="CRITICAL",
                    source=SOURCE_VPN_TUNNEL,
                    message=(
                        f"WireGuard tunnel for {peer.router_name} ({peer.vpn_ip}) "
                        "has no handshake within the timeout."
                    ),
                    device_id=peer.device_id,
                    dedup_key=f"vpn-tunnel:{peer.id}",
                )
                raised += 1

        return VpnHealthReport(
            checked=checked,
            connected=connected,
            disconnected=disconnected,
            alerts_raised=raised,
            alerts_resolved=resolved,
        )
