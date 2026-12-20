"""HTTP client for the wg-easy container - the WireGuard hub.

The hub is a black box we never reimplement: it owns the server keypair, the
client keypairs and the address pool. This adapter is the only place that knows
its REST shape.

Endpoints used:

    POST   /api/session                 {"password": "..."}  -> session cookie
    GET    /api/wireguard/client                             -> list of clients
    POST   /api/wireguard/client        {"name": "..."}      -> new client
    GET    /api/wireguard/client/{id}/configuration          -> .conf (has PrivateKey)
    DELETE /api/wireguard/client/{id}                        -> remove client

The creation response deliberately hides `privateKey`, so it is read from the
client's configuration download. It is used once, by the provisioning use case,
to configure the router, and is never persisted.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

import httpx

from app.vpn.domain.entities.vpn_peer import HubClient
from app.vpn.domain.exceptions import VpnHubUnavailable

logger = logging.getLogger(__name__)


class WireGuardHubAdapter:
    def __init__(
        self,
        *,
        base_url: str,
        password: str,
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = (base_url or "").strip().rstrip("/")
        self._password = password or ""
        self._timeout = timeout
        self._client = httpx.Client(
            base_url=self._base_url,
            timeout=timeout,
            transport=transport,
        )
        self._authenticated = False

    # ------------------------------------------------------- lifecycle -----
    def __enter__(self) -> "WireGuardHubAdapter":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    # ------------------------------------------------------------ auth -----
    def _login(self) -> None:
        if self._authenticated:
            return
        try:
            response = self._client.post(
                "/api/session", json={"password": self._password}
            )
        except httpx.HTTPError as exc:
            raise VpnHubUnavailable(
                f"WireGuard hub at {self._base_url} is unreachable: {exc}"
            ) from exc
        if response.status_code not in (200, 204):
            raise VpnHubUnavailable(
                "The WireGuard hub rejected the configured password."
            )
        # httpx remembers `connect.sid` for every following request.
        self._authenticated = True

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        self._login()
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise VpnHubUnavailable(
                f"WireGuard hub at {self._base_url} is unreachable: {exc}"
            ) from exc

        if response.status_code == 401:
            # Expired session: log in again and replay once.
            self._authenticated = False
            self._login()
            try:
                response = self._client.request(method, path, **kwargs)
            except httpx.HTTPError as exc:
                raise VpnHubUnavailable(
                    f"WireGuard hub at {self._base_url} is unreachable: {exc}"
                ) from exc
        return response

    # ---------------------------------------------------------- queries ----
    def list_clients(self) -> list[HubClient]:
        response = self._request("GET", "/api/wireguard/client")
        if response.status_code >= 400:
            raise VpnHubUnavailable(
                f"The hub refused to list clients ({response.status_code})."
            )
        payload = response.json() if response.content else []
        if not isinstance(payload, list):
            return []
        return [self._to_client(item) for item in payload if isinstance(item, dict)]

    # --------------------------------------------------------- commands ----
    def create_client(self, name: str) -> HubClient:
        response = self._request(
            "POST", "/api/wireguard/client", json={"name": name}
        )
        if response.status_code >= 400:
            raise VpnHubUnavailable(
                f"The hub refused to create the client: {response.text[:200]}"
            )

        payload = response.json() if response.content else {}
        if not isinstance(payload, dict) or not payload.get("id"):
            # Some builds answer 204/empty: read the row back by name.
            payload = self._find_by_name(name)

        client = self._to_client(payload)
        if not client.id or not client.address or not client.public_key:
            self.delete_client(client.id) if client.id else None
            raise VpnHubUnavailable(
                "The hub did not return a usable client (id/address/public key)."
            )

        if not client.private_key or not client.preshared_key:
            # The create response hides both secrets; the .conf download is the
            # only place wg-easy exposes them.
            private_key, preshared_key = self._keys_from_config(client.id)
            client = replace(
                client,
                private_key=client.private_key or private_key,
                preshared_key=client.preshared_key or preshared_key,
            )
        if not client.private_key:
            self.delete_client(client.id)
            raise VpnHubUnavailable(
                "The hub did not expose the client's private key; "
                "the router cannot be configured without it."
            )
        return client

    def delete_client(self, client_id: str) -> None:
        if not client_id:
            return
        response = self._request("DELETE", f"/api/wireguard/client/{client_id}")
        if response.status_code >= 400 and response.status_code != 404:
            raise VpnHubUnavailable(
                f"The hub refused to delete client {client_id} "
                f"({response.status_code})."
            )

    def read_client_keys(self, client_id: str) -> tuple[str, str]:
        """`(private_key, preshared_key)` for a client that already exists.

        Used to regenerate the router script for a VPN-first tunnel: we never
        persist these two values, the hub owns them.
        """
        if not client_id:
            return "", ""
        return self._keys_from_config(client_id)

    # ---------------------------------------------------------- helpers ----
    def _keys_from_config(self, client_id: str) -> tuple[str, str]:
        """Read `PrivateKey` / `PresharedKey` out of the client's .conf."""
        response = self._request(
            "GET", f"/api/wireguard/client/{client_id}/configuration"
        )
        if response.status_code >= 400:
            return "", ""

        private_key = preshared_key = ""
        for line in response.text.splitlines():
            key, _, value = line.partition("=")
            name = key.strip().lower()
            if name == "privatekey":
                private_key = value.strip()
            elif name == "presharedkey":
                preshared_key = value.strip()
        return private_key, preshared_key

    def _find_by_name(self, name: str) -> dict[str, Any]:
        for client in self.list_clients():
            if client.name == name:
                return {
                    "id": client.id,
                    "name": client.name,
                    "address": client.address,
                    "publicKey": client.public_key,
                    "latestHandshakeAt": client.latest_handshake,
                }
        return {}

    @staticmethod
    def _to_client(item: dict[str, Any]) -> HubClient:
        address = item.get("address") or ""
        if not address and isinstance(item.get("addresses"), list):
            address = str(item["addresses"][0]) if item["addresses"] else ""
        # wg-easy has used both spellings across releases.
        handshake = (
            item.get("latestHandshakeAt")
            or item.get("lastHandshakeAt")
            or item.get("latestHandshake")
        )
        return HubClient(
            id=str(item.get("id") or ""),
            name=str(item.get("name") or ""),
            address=str(address).split("/")[0],
            public_key=str(item.get("publicKey") or ""),
            private_key=str(item.get("privateKey") or ""),
            latest_handshake=_parse_timestamp(handshake),
            enabled=bool(item.get("enabled", True)),
        )


def _parse_timestamp(value: Any) -> datetime | None:
    """Accept ISO-8601 (`...Z`) or epoch seconds; return naive UTC."""
    if value in (None, "", 0, "0"):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc).replace(tzinfo=None)
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed
