"""MikroTik REST adapter - the spoke side of the WireGuard tunnel.

RouterOS 7 exposes `/rest/<menu>`; every call below is idempotent so a retried
provisioning converges instead of stacking duplicate interfaces or rules:

    /rest/interface/wireguard          is/are `wg-cloud`
    /rest/interface/wireguard/peers    the hub as the only peer
    /rest/ip/address                   <vpn_ip>/<prefix> on wg-cloud
    /rest/ip/firewall/filter           forward accept for wg-cloud
"""

from __future__ import annotations

import ipaddress
import logging
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.vpn.domain.exceptions import VpnRouterConfigFailed

logger = logging.getLogger(__name__)

INTERFACE_NAME = "wg-cloud"
MANAGED_COMMENT = "hotspot.kubifa-vpn"


class MikroTikVpnAdapter:
    def __init__(
        self,
        *,
        base_url: str,
        username: str,
        password: str,
        timeout: float = 8.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = (base_url or "").rstrip("/")
        self._client = httpx.Client(
            base_url=self._base_url,
            auth=(username, password),
            timeout=timeout,
            verify=False,  # routers on the LAN use self-signed certificates
            transport=transport,
        )

    def __enter__(self) -> "MikroTikVpnAdapter":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    # ------------------------------------------------------------ commands --
    def configure_tunnel(
        self,
        *,
        private_key: str,
        preshared_key: str,
        hub_public_key: str,
        hub_endpoint_host: str,
        hub_endpoint_port: int,
        vpn_ip: str,
        subnet: str,
        listen_port: int,
    ) -> None:
        self._ensure_interface(private_key=private_key, listen_port=listen_port)
        self._ensure_peer(
            hub_public_key=hub_public_key,
            preshared_key=preshared_key,
            endpoint_host=hub_endpoint_host,
            endpoint_port=hub_endpoint_port,
            subnet=subnet,
        )
        self._ensure_address(vpn_ip=vpn_ip, subnet=subnet)
        self._ensure_forward_rule()

    def remove_tunnel(self) -> None:
        """Delete the interface plus everything attached to it."""
        for row in self._list("/rest/ip/address"):
            if str(row.get("interface")) == INTERFACE_NAME:
                self._delete(f"/rest/ip/address/{row.get('.id')}")

        for row in self._list("/rest/ip/firewall/filter"):
            if str(row.get("comment")) == MANAGED_COMMENT:
                self._delete(f"/rest/ip/firewall/filter/{row.get('.id')}")

        for row in self._list("/rest/interface/wireguard"):
            if str(row.get("name")) == INTERFACE_NAME:
                # Peers bound to the interface are removed with it.
                self._delete(f"/rest/interface/wireguard/{row.get('.id')}")

    # ----------------------------------------------------------- interface --
    def _ensure_interface(self, *, private_key: str, listen_port: int) -> None:
        payload = {
            "name": INTERFACE_NAME,
            "listen-port": str(listen_port),
            "private-key": private_key,
        }
        existing = self._find_one("/rest/interface/wireguard", name=INTERFACE_NAME)
        if existing is None:
            self._put("/rest/interface/wireguard", payload)
            return
        self._patch(f"/rest/interface/wireguard/{existing['.id']}", payload)

    def _ensure_peer(
        self,
        *,
        hub_public_key: str,
        preshared_key: str,
        endpoint_host: str,
        endpoint_port: int,
        subnet: str,
    ) -> None:
        payload = {
            "interface": INTERFACE_NAME,
            "public-key": hub_public_key,
            "endpoint-address": endpoint_host,
            "endpoint-port": str(endpoint_port),
            "allowed-address": subnet,
            "persistent-keepalive": "25s",
            "comment": MANAGED_COMMENT,
        }
        # wg-easy issues a PSK per client; without it the handshake never
        # completes even though packets flow in both directions.
        if preshared_key:
            payload["preshared-key"] = preshared_key
        existing = self._find_one(
            "/rest/interface/wireguard/peers", **{"public-key": hub_public_key}
        )
        if existing is None:
            self._put("/rest/interface/wireguard/peers", payload)
            return
        self._patch(f"/rest/interface/wireguard/peers/{existing['.id']}", payload)

    def _ensure_address(self, *, vpn_ip: str, subnet: str) -> None:
        prefix = ipaddress.ip_network(subnet, strict=False).prefixlen
        address = f"{vpn_ip}/{prefix}"
        existing = self._find_one(
            "/rest/ip/address", **{"address": address, "interface": INTERFACE_NAME}
        )
        if existing is not None:
            return
        self._put(
            "/rest/ip/address",
            {"address": address, "interface": INTERFACE_NAME},
        )

    def _ensure_forward_rule(self) -> None:
        existing = self._find_one(
            "/rest/ip/firewall/filter",
            **{"comment": MANAGED_COMMENT},
        )
        if existing is not None:
            return
        self._put(
            "/rest/ip/firewall/filter",
            {
                "chain": "forward",
                "action": "accept",
                "in-interface": INTERFACE_NAME,
                "comment": MANAGED_COMMENT,
            },
        )

    # ------------------------------------------------------------- plumbing --
    def _find_one(self, path: str, **match: str) -> dict[str, Any] | None:
        for row in self._list(path):
            if all(str(row.get(key)) == value for key, value in match.items()):
                return row
        return None

    def _list(self, path: str) -> list[dict[str, Any]]:
        response = self._request("GET", path)
        payload = response.json() if response.content else []
        return [row for row in payload if isinstance(row, dict)] if isinstance(payload, list) else []

    def _put(self, path: str, payload: dict[str, Any]) -> None:
        self._request("PUT", path, payload)

    def _patch(self, path: str, payload: dict[str, Any]) -> None:
        self._request("PATCH", path, payload)

    def _delete(self, path: str) -> None:
        self._request("DELETE", path)

    def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> httpx.Response:
        try:
            response = self._client.request(method, path, json=payload)
        except httpx.HTTPError as exc:
            raise VpnRouterConfigFailed(
                f"{self._base_url} is unreachable: {exc}"
            ) from exc
        if response.status_code >= 400:
            detail = response.text.strip()[:300]
            raise VpnRouterConfigFailed(
                f"{method} {path} failed ({response.status_code}): {detail}"
            )
        return response


class MikroTikVpnAdapterFactory:
    def __init__(self, *, timeout: float = 8.0) -> None:
        self._timeout = timeout

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "MikroTikVpnAdapterFactory":
        resolved = settings or get_settings()
        return cls(timeout=resolved.device_api_timeout_seconds)

    def __call__(self, device: Any) -> MikroTikVpnAdapter:
        # Device Management stores api_port for the binary API; REST listens on
        # 80 unless the admin registered an explicit REST port.
        port = device.api_port if device.protocol == "rest" else 80
        return MikroTikVpnAdapter(
            base_url=f"http://{device.host_ip}:{port}",
            username=device.username,
            password=device.password,
            timeout=self._timeout,
        )
