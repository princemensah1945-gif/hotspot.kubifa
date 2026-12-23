"""HTTP client for the wg-easy container - the WireGuard hub.

The hub is a black box we never reimplement: it owns the server keypair, the
client keypairs and the address pool. This adapter is the only place that knows
its REST shape.

wg-easy **v15** API (the v14 endpoints /api/session + /api/wireguard/client are
GONE in v15, which is the first release that supports a custom interface name
via WG_INTERFACE):

    GET    /api/client                       -> {clients: [...], total, page, pageSize}
    POST   /api/client       {"name": ...}   -> {success: true, clientId}
    GET    /api/client/{id}                  -> one client (no keys)
    GET    /api/client/{id}/configuration    -> .conf (has PrivateKey)
    DELETE /api/client/{id}                  -> {success: true}

Authentication is HTTP Basic auth with the wg-easy admin credentials (the
v15 session-cookie flow is not needed for machine clients).

The client detail/creation responses deliberately hide `privateKey`, so it is
read from the client's configuration download. It is used once, by the
provisioning use case, to configure the router, and is never persisted.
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

#: Fields of the v15 `ClientUpdateSchema` (POST /api/client/{id} replaces the
#: whole client, so every one of them must be echoed back on update).
_UPDATE_FIELDS: tuple[str, ...] = (
    "name",
    "enabled",
    "expiresAt",
    "ipv4Address",
    "ipv6Address",
    "preUp",
    "postUp",
    "preDown",
    "postDown",
    "allowedIps",
    "serverAllowedIps",
    "firewallIps",
    "mtu",
    "jC",
    "jMin",
    "jMax",
    "i1",
    "i2",
    "i3",
    "i4",
    "i5",
    "contentPaddingAddition",
    "rekeyAfterTime",
    "rekeyTimeout",
    "rejectAfterTime",
    "keepaliveTimeout",
    "maxHandshakeAttempts",
    "disableCookies",
    "persistentKeepalive",
    "serverEndpoint",
    "dns",
)


class WireGuardHubAdapter:
    def __init__(
        self,
        *,
        base_url: str,
        password: str,
        username: str = "",
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = (base_url or "").strip().rstrip("/")
        self._username = (username or "").strip()
        self._password = password or ""
        self._timeout = timeout
        auth = (
            httpx.BasicAuth(self._username, self._password)
            if self._username or self._password
            else None
        )
        self._client = httpx.Client(
            base_url=self._base_url,
            timeout=timeout,
            transport=transport,
            auth=auth,
        )

    # ------------------------------------------------------- lifecycle -----
    def __enter__(self) -> "WireGuardHubAdapter":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    # ---------------------------------------------------------- request ----
    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise VpnHubUnavailable(
                f"WireGuard hub at {self._base_url} is unreachable: {exc}"
            ) from exc

        if response.status_code == 401:
            raise VpnHubUnavailable(
                "The WireGuard hub rejected the configured credentials "
                "(WG_HUB_USERNAME / WG_HUB_PASSWORD)."
            )
        if response.status_code == 403:
            raise VpnHubUnavailable(
                "The WireGuard hub refused the request (403). If TRUSTED_PROXIES "
                "is set on wg-easy, send a matching Origin header."
            )
        return response

    # ---------------------------------------------------------- queries ----
    def list_clients(self) -> list[HubClient]:
        """Every client, walking the v15 paginated `/api/client` response."""
        clients: list[HubClient] = []
        page = 1
        page_size = 100
        while True:
            response = self._request(
                "GET", "/api/client", params={"page": page, "pageSize": page_size}
            )
            if response.status_code >= 400:
                raise VpnHubUnavailable(
                    f"The hub refused to list clients ({response.status_code})."
                )
            payload = response.json() if response.content else {}
            if isinstance(payload, list):
                # Tolerate a bare list (older/patched builds).
                return [
                    self._to_client(item)
                    for item in payload
                    if isinstance(item, dict)
                ]
            if not isinstance(payload, dict):
                return clients
            items = payload.get("clients") or []
            clients.extend(
                self._to_client(item) for item in items if isinstance(item, dict)
            )
            total = payload.get("total")
            if not items or not isinstance(total, int) or page * page_size >= total:
                return clients
            page += 1

    # --------------------------------------------------------- commands ----
    def create_client(self, name: str) -> HubClient:
        # `expiresAt` is nullable but required by the v15 schema.
        response = self._request(
            "POST", "/api/client", json={"name": name, "expiresAt": None}
        )
        if response.status_code >= 400:
            raise VpnHubUnavailable(
                f"The hub refused to create the client: {response.text[:200]}"
            )

        payload = response.json() if response.content else {}
        client_id = ""
        if isinstance(payload, dict):
            client_id = str(payload.get("clientId") or payload.get("id") or "")

        if client_id:
            # v15 answers {success, clientId}; the row itself is a second call.
            client = self._fetch_client(client_id)
        else:
            # Some builds answer 204/empty: read the row back by name.
            client = self._find_by_name(name)

        if not client.id or not client.address or not client.public_key:
            self.delete_client(client.id) if client.id else None
            raise VpnHubUnavailable(
                "The hub did not return a usable client (id/address/public key)."
            )

        # v15 creates clients with `serverAllowedIps: []`, which leaves the
        # hub's peer without any address -> handshake never completes.
        self._seed_server_allowed_ips(client)

        if not client.private_key or not client.preshared_key:
            # The detail response hides both secrets; the .conf download is the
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

    def _seed_server_allowed_ips(self, client: HubClient) -> None:
        """Give the hub's peer an AllowedIPs entry for the tunnel address.

        wg-easy v15 creates clients with `serverAllowedIps: []`. That list is
        the SERVER side of WireGuard crypto-routing: with it empty the hub has
        no allowed address for the peer, so packets from 10.200.0.x are
        dropped and the tunnel stays DISCONNECTED with "Last handshake: Never".
        The web UI sets this in the client dialog; the create API does not, so
        we POST the full update (v15 replaces the whole row) with the client's
        own /32.
        """
        if not client.id or not client.address:
            return
        wanted = f"{client.address}/32"

        response = self._request("GET", f"/api/client/{client.id}")
        if response.status_code >= 400 or not response.content:
            return
        detail = response.json()
        if not isinstance(detail, dict):
            return
        existing = detail.get("serverAllowedIps") or []
        if isinstance(existing, list) and wanted in existing:
            return

        payload: dict[str, Any] = {
            key: detail.get(key) for key in _UPDATE_FIELDS if key in detail
        }
        for key in ("preUp", "postUp", "preDown", "postDown"):
            payload[key] = payload.get(key) or ""
        payload.setdefault("name", client.name)
        payload.setdefault("enabled", True)
        payload.setdefault("persistentKeepalive", 0)
        payload["serverAllowedIps"] = [wanted]

        update = self._request("POST", f"/api/client/{client.id}", json=payload)
        if update.status_code >= 400:
            raise VpnHubUnavailable(
                f"The hub refused to allow {wanted} on client {client.id}: "
                f"{update.text[:200]}"
            )

    def _fetch_client(self, client_id: str) -> HubClient:
        response = self._request("GET", f"/api/client/{client_id}")
        if response.status_code >= 400:
            return HubClient(id=str(client_id), name="", address="", public_key="")
        payload = response.json() if response.content else {}
        if not isinstance(payload, dict):
            return HubClient(id=str(client_id), name="", address="", public_key="")
        return self._to_client(payload)

    def delete_client(self, client_id: str) -> None:
        if not client_id:
            return
        response = self._request("DELETE", f"/api/client/{client_id}")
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
            "GET", f"/api/client/{client_id}/configuration"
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

    def _find_by_name(self, name: str) -> HubClient:
        for client in self.list_clients():
            if client.name == name:
                return client
        return HubClient(id="", name="", address="", public_key="")

    @staticmethod
    def _to_client(item: dict[str, Any]) -> HubClient:
        # v15 spells it `ipv4Address`; v14 used `address` (+ `addresses`).
        address = (
            item.get("ipv4Address")
            or item.get("address")
            or ""
        )
        if not address and isinstance(item.get("addresses"), list):
            address = str(item["addresses"][0]) if item["addresses"] else ""
        handshake = (
            item.get("latestHandshakeAt")
            or item.get("lastHandshakeAt")
            or item.get("latestHandshake")
        )
        preshared = item.get("preSharedKey") or item.get("presharedKey") or ""
        return HubClient(
            id=str(item.get("id") or ""),
            name=str(item.get("name") or ""),
            address=str(address).split("/")[0],
            public_key=str(item.get("publicKey") or ""),
            private_key=str(item.get("privateKey") or ""),
            preshared_key=str(preshared),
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
