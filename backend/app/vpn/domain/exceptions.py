"""Expected failures of the VPN context."""

from __future__ import annotations

from app.shared.exceptions import AppError


class VpnError(AppError):
    code = "vpn_error"
    http_status = 400
    default_message = "The VPN request could not be processed."


class InvalidVpnPeer(VpnError):
    code = "invalid_vpn_peer"
    default_message = "The VPN peer definition is invalid."


class VpnPeerNotFound(VpnError):
    code = "vpn_peer_not_found"
    http_status = 404
    default_message = "VPN peer not found."


class VpnPeerAlreadyExists(VpnError):
    code = "vpn_peer_exists"
    http_status = 409
    default_message = "This router is already joined to the VPN."


class VpnHubUnavailable(VpnError):
    """The wg-easy container did not answer (down, wrong URL or bad login)."""

    code = "vpn_hub_unavailable"
    http_status = 503
    default_message = "The WireGuard hub is unreachable."


class VpnRouterConfigFailed(VpnError):
    """The router accepted the tunnel but a REST call failed."""

    code = "vpn_router_config_failed"
    http_status = 502
    default_message = "The MikroTik router rejected the VPN configuration."


class VpnProvisioningFailed(VpnError):
    """Either side failed; the hub client has already been rolled back."""

    code = "vpn_provisioning_failed"
    http_status = 502
    default_message = "The VPN tunnel could not be provisioned."
