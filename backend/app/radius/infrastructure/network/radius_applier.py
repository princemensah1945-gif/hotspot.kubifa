"""Push a RADIUS configuration to a MikroTik router over the REST API.

RouterOS 7 exposes `/rest/radius/add`; the device credentials stored by the
Devices context are reused. The device's `api_port` is used when it is already
a REST port (80/443/8443); a binary-API device falls back to port 80.
"""

from __future__ import annotations

import ipaddress
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from app.core.config import Settings, get_settings
from app.devices.domain.entities.device import Device
from app.radius.domain.entities.radius_config import RadiusConfig
from app.radius.domain.exceptions import RadiusApplyError

if TYPE_CHECKING:  # pragma: no cover - typing only
    import httpx

try:  # pragma: no cover - exercised through the adapter itself
    import httpx as _httpx
except ModuleNotFoundError:  # pragma: no cover
    _httpx = None  # type: ignore[assignment]

_TLS_PORTS = frozenset({443, 8443})
_REST_PORTS = frozenset({80, 443, 8443})


class MikroTikRadiusApplier:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        timeout: float = 8.0,
        verify_tls: bool = False,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._timeout = timeout
        self._verify_tls = verify_tls
        self._client: "httpx.Client | None" = None

    @property
    def _scheme(self) -> str:
        return "https" if self._port in _TLS_PORTS else "http"

    def open(self) -> None:
        if self._client is not None:
            return
        if _httpx is None:  # pragma: no cover
            raise RadiusApplyError(
                "httpx is not installed in this image; rebuild the backend."
            )
        self._client = _httpx.Client(
            base_url=f"{self._scheme}://{self._host}:{self._port}/rest",
            auth=(self._username, self._password),
            timeout=self._timeout,
            verify=self._verify_tls,
            follow_redirects=False,
        )

    def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            client.close()

    def apply(self, config: RadiusConfig) -> dict[str, Any]:
        """Create or update the router's RADIUS client (idempotent)."""
        if self._client is None:
            raise RadiusApplyError("The router API session is not open.")
        assert _httpx is not None  # narrowed by open()

        # RouterOS /radius/add only accepts an IP literal. A Docker service
        # name such as `freeradius` produces the misleading
        # "invalid or unexpected argument base" error, so reject it early.
        try:
            ipaddress.ip_address(config.server_ip)
        except ValueError as exc:
            raise RadiusApplyError(
                "RouterOS /radius/add requires the RADIUS server's IP address "
                f"as reachable from the router; {config.server_ip!r} is not an "
                "IP address (Docker host names cannot be resolved by the router)."
            ) from exc

        # Do not add a dead client: prove the router can reach the server.
        self._ensure_reachable(config)

        payload = {
            "service": "hotspot",
            "address": config.server_ip,
            "secret": config.secret,
            "authentication-port": str(config.auth_port),
            "accounting-port": str(config.acct_port),
            "comment": f"hotspot.kubifa RADIUS: {config.name}",
        }

        existing = self._matching_entries(config)
        if existing:
            # Update the first matching entry and delete duplicates left by
            # earlier non-idempotent applies.
            keep = existing[0]
            for duplicate in existing[1:]:
                self._request(
                    "POST", "/radius/remove", json={".id": duplicate.get(".id")}
                )
            entry_id = str(keep.get(".id", "") or "")
            if not entry_id:
                raise RadiusApplyError(
                    "The router returned a RADIUS entry without an id."
                )
            response = self._request(
                "PATCH", f"/radius/{quote(entry_id, safe='*')}", json=payload
            )
            if response.status_code >= 400:
                response = self._request(
                    "POST", "/radius/set", json={".id": entry_id, **payload}
                )
        else:
            response = self._request("POST", "/radius/add", json=payload)

        self._raise_for_status(response, "/radius/add")
        if not response.content:
            return {}
        data = response.json()
        return data if isinstance(data, dict) else {"result": data}

    def _matching_entries(self, config: RadiusConfig) -> list[dict[str, Any]]:
        response = self._request("GET", "/radius")
        if response.status_code in (401, 403):
            raise RadiusApplyError(
                "The router rejected the API credentials for /radius."
            )
        if response.status_code >= 400:
            return []
        data = response.json() if response.content else []
        if isinstance(data, dict):
            data = [data]
        return [
            row
            for row in data
            if isinstance(row, dict)
            and str(row.get("address", "")) == config.server_ip
            and str(row.get("service", "")) == "hotspot"
        ]

    def _request(
        self,
        method: str,
        path: str,
        json: dict[str, Any] | None = None,
    ) -> "httpx.Response":
        if self._client is None:
            raise RadiusApplyError("The router API session is not open.")
        assert _httpx is not None  # narrowed by open()
        try:
            return self._client.request(method, path, json=json)
        except (_httpx.ConnectError, _httpx.ConnectTimeout) as exc:
            raise RadiusApplyError(
                f"Cannot reach {self._host}:{self._port}: {exc}"
            ) from exc
        except _httpx.HTTPError as exc:
            raise RadiusApplyError(
                f"Connection to {self._host}:{self._port} failed: {exc}"
            ) from exc

    @staticmethod
    def _raise_for_status(response: "httpx.Response", path: str) -> None:
        if response.status_code in (401, 403):
            raise RadiusApplyError(
                "The router rejected the API credentials for /radius/add."
            )
        if response.status_code >= 400:
            detail = response.text[:200]
            if "invalid or unexpected argument base" in response.text:
                detail = (
                    "RouterOS rejected the address. Use the RADIUS server's IP "
                    "as seen from the router, not a Docker host name."
                )
            raise RadiusApplyError(
                f"{path}: HTTP {response.status_code} - {detail}"
            )

    def _ensure_reachable(self, config: RadiusConfig) -> None:
        """Ping the RADIUS IP from the router before creating the client."""
        if self._client is None:
            raise RadiusApplyError("The router API session is not open.")
        assert _httpx is not None  # narrowed by open()

        try:
            response = self._client.post(
                "/ping", json={"address": config.server_ip, "count": "2"}
            )
        except (_httpx.ConnectError, _httpx.ConnectTimeout) as exc:
            raise RadiusApplyError(
                f"Cannot reach {self._host}:{self._port}: {exc}"
            ) from exc
        except _httpx.HTTPError as exc:
            raise RadiusApplyError(
                f"Connection to {self._host}:{self._port} failed: {exc}"
            ) from exc

        if response.status_code >= 400:
            # A ping API quirk must not block /radius/add; it will report.
            return

        rows = response.json() if response.content else []
        if isinstance(rows, dict):
            rows = [rows]
        replies = any(
            int(row.get("received", 0) or 0) > 0
            for row in rows
            if isinstance(row, dict)
        )
        if not replies:
            raise RadiusApplyError(
                f"The router cannot reach the RADIUS server at "
                f"{config.server_ip}:{config.auth_port}. Publish UDP 1812/1813 "
                "on an address reachable from the router and allow it in the "
                "router firewall."
            )


class RadiusApplierFactory:
    def __init__(self, *, timeout_seconds: float = 8.0) -> None:
        self._timeout = timeout_seconds

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "RadiusApplierFactory":
        settings = settings or get_settings()
        return cls(timeout_seconds=settings.device_api_timeout_seconds)

    def __call__(self, device: Device) -> MikroTikRadiusApplier:
        port = device.api_port if device.api_port in _REST_PORTS else 80
        return MikroTikRadiusApplier(
            host=device.host_ip,
            port=port,
            username=device.username,
            password=device.password,
            timeout=self._timeout,
        )
