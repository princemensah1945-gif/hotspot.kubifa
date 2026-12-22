"""The 7-step health gate (auto-discovery).

One synchronous, side-effect-free sequence answers "can this router serve
hotspot clients right now?" and returns a per-step report the admin UI renders
verbatim:

    1. API Reachability  - raw TCP connect to `host_ip:api_port`
    2. API Read (auth)   - log in with the *device's own* API credentials
    3. Service Check     - `/ip/service`: is API / API-SSL (or www for REST) on
    4. LAN Discovery     - `/ip/address`: the router's own local addresses
    5. Hotspot Discovery - `/ip/hotspot`: every advertised hotspot address
    6. RADIUS NAS Check  - the `nas` row exists and its secret matches
    7. Internet Check    - the router itself can ping 8.8.8.8

Step 1 is a raw socket on purpose: a router with a broken librouteros login
must still be distinguishable from a router that is powered off.

The service never writes to the database. It reports; the `ProbeDevice` use
case decides what to persist. It depends only on ports (`MikroTikPort` factory,
`NasRepository`), so the transport and the storage stay replaceable.
"""

from __future__ import annotations

import socket
from dataclasses import dataclass, field
from datetime import datetime
from ipaddress import IPv4Network, ip_address, ip_network
from typing import TYPE_CHECKING, Any, Callable

from app.devices.domain.entities.device import (
    ACTIVE,
    RADIUS_MISMATCH,
    RADIUS_MISSING,
    RADIUS_PENDING,
    RADIUS_REGISTERED,
    UNREACHABLE,
    Device,
)
from app.devices.domain.exceptions import (
    DeviceAuthenticationError,
    DeviceConnectError,
    DeviceError,
)
from app.devices.domain.repositories.nas_repository import NasRepository
from app.shared.clock import utcnow

if TYPE_CHECKING:  # typing only - the domain must not import infrastructure
    from app.devices.infrastructure.network.mikrotik_adapter import (
        AdapterFactory,
        MikroTikPort,
    )

STEP_API_REACHABILITY = 1
STEP_API_AUTH = 2
STEP_SERVICE_CHECK = 3
STEP_LAN_DISCOVERY = 4
STEP_HOTSPOT_DISCOVERY = 5
STEP_RADIUS_NAS_CHECK = 6
STEP_INTERNET_CHECK = 7

STEP_NAMES: dict[int, str] = {
    STEP_API_REACHABILITY: "api_reachability",
    STEP_API_AUTH: "api_auth",
    STEP_SERVICE_CHECK: "service_check",
    STEP_LAN_DISCOVERY: "lan_discovery",
    STEP_HOTSPOT_DISCOVERY: "hotspot_discovery",
    STEP_RADIUS_NAS_CHECK: "radius_nas_check",
    STEP_INTERNET_CHECK: "internet_check",
}

# Services that prove RouterOS accepts API traffic. `www*` covers the REST API
# served on 80/443 by RouterOS 7.
_API_SERVICES = {"api", "api-ssl"}
_WEB_SERVICES = {"www", "www-ssl", "rest"}

# One step's verdict: (passed, human detail, machine-readable data).
StepOutcome = tuple[bool, str, dict[str, Any]]


@dataclass(frozen=True, slots=True)
class HealthStep:
    step: int
    name: str
    ok: bool
    detail: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class HealthReport:
    device_id: int | None
    host_ip: str
    status: str
    ok: bool
    checked_at: datetime
    steps: tuple[HealthStep, ...]

    def step(self, number: int) -> HealthStep | None:
        for step in self.steps:
            if step.step == number:
                return step
        return None

    @property
    def failed_steps(self) -> tuple[HealthStep, ...]:
        return tuple(step for step in self.steps if not step.ok)

    @property
    def os_version(self) -> str | None:
        hop = self.step(STEP_API_AUTH)
        if hop is None:
            return None
        value = hop.data.get("os_version")
        return str(value) if value else None

    @property
    def lan_ips(self) -> list[str]:
        hop = self.step(STEP_LAN_DISCOVERY)
        return list(hop.data.get("addresses") or []) if hop else []

    @property
    def hotspot_addresses(self) -> list[str]:
        hop = self.step(STEP_HOTSPOT_DISCOVERY)
        return list(hop.data.get("addresses") or []) if hop else []

    @property
    def hotspot_subnets(self) -> list[dict[str, str]]:
        hop = self.step(STEP_HOTSPOT_DISCOVERY)
        return list(hop.data.get("subnets") or []) if hop else []

    @property
    def services(self) -> list[dict[str, Any]]:
        hop = self.step(STEP_SERVICE_CHECK)
        return list(hop.data.get("services") or []) if hop else []

    @property
    def radius_status(self) -> str:
        hop = self.step(STEP_RADIUS_NAS_CHECK)
        if hop is None:
            return RADIUS_MISSING
        return str(hop.data.get("radius_status") or RADIUS_MISSING)

    @property
    def nasname(self) -> str | None:
        hop = self.step(STEP_RADIUS_NAS_CHECK)
        value = hop.data.get("nasname") if hop else None
        return str(value) if value else None


class HealthService:
    """Orchestrates the gate. One instance per request is fine (stateless)."""

    def __init__(
        self,
        *,
        nas_repository: NasRepository,
        adapter_factory: "AdapterFactory",
        clock: Callable[[], datetime] = utcnow,
        tcp_timeout_seconds: float = 4.0,
        ping_target: str = "8.8.8.8",
        ping_count: int = 3,
    ) -> None:
        self._nas_repository = nas_repository
        self._adapter_factory = adapter_factory
        self._clock = clock
        self._tcp_timeout_seconds = tcp_timeout_seconds
        self._ping_target = ping_target
        self._ping_count = ping_count

    # ------------------------------------------------------------------ api --
    def run(self, device: Device) -> HealthReport:
        steps: dict[int, HealthStep] = {}
        checked_at = self._clock()

        # -- Step 1: raw TCP ------------------------------------------------
        tcp_error = self._tcp_probe(
            device.host_ip, device.api_port, self._tcp_timeout_seconds
        )
        steps[STEP_API_REACHABILITY] = HealthStep(
            step=STEP_API_REACHABILITY,
            name=STEP_NAMES[STEP_API_REACHABILITY],
            ok=tcp_error is None,
            detail=tcp_error
            or f"TCP {device.host_ip}:{device.api_port} accepted a connection.",
            data={"host": device.host_ip, "port": device.api_port},
        )
        if tcp_error is not None:
            return self._report(
                device,
                steps,
                checked_at,
                skip_reason=f"API port {device.api_port} is not reachable",
            )

        # -- Steps 2..7 share one authenticated session ---------------------
        adapter = self._adapter_factory(device)
        try:
            steps[STEP_API_AUTH] = self._safe(
                STEP_API_AUTH, lambda: self._authenticate(adapter)
            )
            if not steps[STEP_API_AUTH].ok:
                return self._report(
                    device, steps, checked_at, skip_reason="API authentication failed"
                )

            checks: list[tuple[int, Callable[[], StepOutcome]]] = [
                (STEP_SERVICE_CHECK, lambda: self._service_check(adapter, device)),
                (STEP_LAN_DISCOVERY, lambda: self._lan_discovery(adapter)),
                (STEP_HOTSPOT_DISCOVERY, lambda: self._hotspot_discovery(adapter)),
                (STEP_RADIUS_NAS_CHECK, lambda: self._radius_check(device)),
                (STEP_INTERNET_CHECK, lambda: self._internet_check(adapter)),
            ]
            for number, action in checks:
                step = self._safe(number, action)
                steps[number] = step
                # A dropped session makes every later step meaningless.
                if step.data.get("fatal"):
                    break
        finally:
            try:
                adapter.close()
            except Exception:  # noqa: BLE001 - closing must never mask a probe
                pass

        return self._report(device, steps, checked_at)

    # ---------------------------------------------------------------- steps --
    def _authenticate(self, adapter: "MikroTikPort") -> StepOutcome:
        adapter.open()
        identity = adapter.identity() or {}
        os_version = (
            identity.get("version") or identity.get("os-version") or ""
        ).strip() if isinstance(identity, dict) else ""
        board = (
            (identity.get("board-name") or identity.get("board") or "").strip()
            if isinstance(identity, dict)
            else ""
        )
        detail = "Logged in with the device API account."
        if os_version:
            detail = f"Logged in as RouterOS {os_version}"
            detail += f" ({board})." if board else "."
        return True, detail, {"os_version": os_version or None, "board": board or None}

    def _service_check(
        self, adapter: "MikroTikPort", device: Device
    ) -> StepOutcome:
        rows = [_normalise_service(row) for row in adapter.list_services()]
        enabled = [row for row in rows if row["enabled"]]
        names = {row["name"] for row in enabled}
        ports = {row["port"] for row in enabled}

        api_on = bool(names & _API_SERVICES) or bool(ports & {8728, 8729})
        web_on = bool(names & _WEB_SERVICES) or bool(ports & {80, 443})

        # An empty list means the router hides /ip/service: the transport is
        # already proven by step 2, so do not fail the gate on missing data.
        ok = (api_on or web_on) if rows else True
        if not rows:
            detail = "Service list empty; the transport used by step 2 is active."
        elif ok:
            detail = "Enabled: " + ", ".join(
                f"{row['name']}/{row['port']}" for row in enabled
            )
        else:
            detail = (
                "Neither API (8728) nor API-SSL (8729) is enabled on this router."
            )
        return ok, detail, {
            "services": rows,
            "api_enabled": api_on,
            "web_enabled": web_on,
            "protocol": device.protocol,
        }

    def _lan_discovery(self, adapter: "MikroTikPort") -> StepOutcome:
        rows = adapter.list_ip_addresses()
        addresses: list[str] = []
        networks: list[str] = []
        for row in rows:
            if _is_disabled(row):
                continue
            address = _host_part(row.get("address"))
            if not address:
                continue
            addresses.append(address)
            network = _host_part(row.get("network"))
            if network:
                networks.append(f"{network}/{_prefix_length(row.get('address'))}")

        if not addresses:
            return False, "The router reports no enabled IP address.", {
                "addresses": [],
                "networks": [],
            }
        return (
            True,
            f"Discovered {len(addresses)} local address(es): {', '.join(addresses)}.",
            {"addresses": addresses, "networks": networks},
        )

    def _hotspot_discovery(
        self, adapter: "MikroTikPort"
    ) -> StepOutcome:
        rows = [row for row in adapter.list_hotspots() if not _is_disabled(row)]
        if not rows:
            return (
                False,
                "No hotspot server is configured on this router, so it cannot "
                "serve hotspot.kubifa vouchers yet.",
                {"addresses": [], "servers": [], "subnets": []},
            )
        interface_addresses, interface_networks = self._interface_address_details(
            adapter
        )
        pool_addresses = self._pool_addresses(adapter)

        addresses: list[str] = []
        servers: list[dict[str, Any]] = []
        subnets: list[dict[str, str]] = []
        seen_subnets: set[str] = set()
        for row in rows:
            server_name = str(row.get("name") or "").strip()
            server_interface = str(row.get("interface") or "").strip()
            address_pool = str(row.get("address-pool") or "").strip()
            address = (
                _host_part(row.get("address"))
                or interface_addresses.get(server_interface, "")
                or pool_addresses.get(address_pool, "")
            )
            if address:
                addresses.append(address)
            servers.append(
                {
                    "name": server_name,
                    "address": address or None,
                    "interface": server_interface or None,
                    "profile": str(row.get("profile") or "") or None,
                }
            )

            network_info = self._match_interface_network(
                interface_networks.get(server_interface, []), address
            )
            if network_info is not None:
                subnet, gateway = network_info
                if subnet not in seen_subnets:
                    seen_subnets.add(subnet)
                    subnets.append(
                        {
                            "subnet": subnet,
                            "gateway": gateway,
                            "interface": server_interface,
                            "server_name": server_name,
                        }
                    )
        if not addresses:
            return (
                False,
                "A hotspot server is configured but neither its interface nor "
                "its address pool exposes an address.",
                {"addresses": [], "servers": servers, "subnets": subnets},
            )
        detail = f"Advertised hotspot address(es): {', '.join(addresses)}."
        if subnets:
            detail += " Subnets: " + ", ".join(item["subnet"] for item in subnets) + "."
        return (
            True,
            detail,
            {"addresses": addresses, "servers": servers, "subnets": subnets},
        )

    @staticmethod
    def _interface_address_details(
        adapter: "MikroTikPort",
    ) -> tuple[dict[str, str], dict[str, list[tuple[str, str]]]]:
        """First enabled address plus CIDR networks per interface."""
        addresses: dict[str, str] = {}
        networks: dict[str, list[tuple[str, str]]] = {}
        try:
            rows = adapter.list_ip_addresses()
        except DeviceError:
            return addresses, networks
        for row in rows:
            if _is_disabled(row):
                continue
            name = str(row.get("interface") or "").strip()
            host = _host_part(row.get("address"))
            if not name or not host:
                continue
            addresses.setdefault(name, host)
            raw = str(row.get("address") or "").strip()
            if not raw:
                continue
            try:
                network = ip_network(raw, strict=False)
            except ValueError:
                continue
            if isinstance(network, IPv4Network):
                gateway = host or str(network.network_address + 1)
                networks.setdefault(name, []).append((str(network), gateway))
        return addresses, networks

    @staticmethod
    def _match_interface_network(
        networks: list[tuple[str, str]], address: str
    ) -> tuple[str, str] | None:
        if not networks:
            return None
        if address:
            try:
                parsed = ip_address(address)
            except ValueError:
                parsed = None
            if parsed is not None:
                for subnet, gateway in networks:
                    try:
                        if parsed in ip_network(subnet, strict=False):
                            return subnet, gateway
                    except ValueError:
                        continue
        return networks[0]

    @staticmethod
    def _pool_addresses(adapter: "MikroTikPort") -> dict[str, str]:
        """First address of each pool range, keyed by pool name."""
        mapping: dict[str, str] = {}
        try:
            rows = adapter.list_ip_pools()
        except DeviceError:
            return mapping
        for row in rows:
            name = str(row.get("name") or "").strip()
            first = _host_part(str(row.get("ranges") or "").split("-", 1)[0])
            if name and first and name not in mapping:
                mapping[name] = first
        return mapping

    def _radius_check(self, device: Device) -> StepOutcome:
        # Test-connection probes unsaved credentials: there cannot be a `nas`
        # row yet because the device does not exist. Creation writes the row
        # immediately after a successful dry-run, so treat this as pending.
        if device.id is None:
            return (
                True,
                "NAS row will be registered when this device is saved.",
                {
                    "nasname": device.nas_address,
                    "radius_status": RADIUS_PENDING,
                    "secret_matches": False,
                    "pending": True,
                },
            )

        for candidate in device.radius_candidates:
            nas = self._nas_repository.find(candidate)
            if nas is None:
                continue
            if nas.matches_secret(device.nas_secret):
                return (
                    True,
                    f"NAS {nas.nasname!r} registered with the expected secret.",
                    {
                        "nasname": nas.nasname,
                        "radius_status": RADIUS_REGISTERED,
                        "secret_matches": True,
                    },
                )
            return (
                False,
                f"NAS {nas.nasname!r} exists but its secret differs from the "
                "device secret; RADIUS logins will be rejected.",
                {
                    "nasname": nas.nasname,
                    "radius_status": RADIUS_MISMATCH,
                    "secret_matches": False,
                },
            )

        return (
            False,
            "No `nas` row advertises this device (tried: "
            + ", ".join(device.radius_candidates)
            + ").",
            {
                "nasname": device.nas_address,
                "radius_status": RADIUS_MISSING,
                "secret_matches": False,
            },
        )

    def _internet_check(self, adapter: "MikroTikPort") -> StepOutcome:
        result = adapter.ping(self._ping_target, self._ping_count)
        sent = _as_int(result.get("sent"))
        received = _as_int(result.get("received"))
        status = str(result.get("status") or "").lower()

        # RouterOS reports either counters or a per-packet status.
        ok = (received or 0) > 0 or status == "success"
        detail = (
            f"Router can reach {self._ping_target} "
            f"({received if received is not None else '?'}/{sent or self._ping_count} replies)."
            if ok
            else f"Router cannot reach {self._ping_target}: {result or 'no reply'}."
        )
        return ok, detail, {
            "target": self._ping_target,
            "sent": sent,
            "received": received,
            "status": status or None,
        }

    # -------------------------------------------------------------- helpers --
    @staticmethod
    def _tcp_probe(host: str, port: int, timeout: float) -> str | None:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return None
        except OSError as exc:
            return f"TCP {host}:{port} failed: {exc}"

    def _safe(
        self,
        number: int,
        action: Callable[[], StepOutcome],
    ) -> HealthStep:
        """Run one step; a probe must report failures, never raise."""
        try:
            ok, detail, data = action()
        except (DeviceConnectError, DeviceAuthenticationError) as exc:
            return HealthStep(number, STEP_NAMES[number], False, exc.message, {"fatal": True})
        except Exception as exc:  # noqa: BLE001 - deliberate: report, never 500
            return HealthStep(
                number,
                STEP_NAMES[number],
                False,
                f"{type(exc).__name__}: {exc}",
                {},
            )
        return HealthStep(number, STEP_NAMES[number], ok, detail, data)

    def _report(
        self,
        device: Device,
        steps: dict[int, HealthStep],
        checked_at: datetime,
        *,
        skip_reason: str | None = None,
    ) -> HealthReport:
        ordered: list[HealthStep] = []
        for number in range(1, 8):
            if number in steps:
                ordered.append(steps[number])
                continue
            ordered.append(
                HealthStep(
                    step=number,
                    name=STEP_NAMES[number],
                    ok=False,
                    detail=f"Skipped: {skip_reason or 'a previous step failed'}.",
                    data={"skipped": True},
                )
            )

        gate_passed = all(step.ok for step in ordered)
        # Only a reachable, authenticated router counts as ACTIVE. A device that
        # answers on 8728 but rejects the credentials is not usable.
        status = ACTIVE if (steps.get(1) and steps[1].ok and steps.get(2) and steps[2].ok) else UNREACHABLE
        return HealthReport(
            device_id=device.id,
            host_ip=device.host_ip,
            status=status,
            ok=gate_passed,
            checked_at=checked_at,
            steps=tuple(ordered),
        )


# --------------------------------------------------------------------------- #
# Parsing helpers - RouterOS mixes strings and booleans between transports.
# --------------------------------------------------------------------------- #
def _as_int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _is_disabled(row: dict[str, Any]) -> bool:
    value = row.get("disabled")
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "yes", "1"}


def _normalise_service(row: dict[str, Any]) -> dict[str, Any]:
    port = _as_int(row.get("port"))
    return {
        "name": str(row.get("name") or "").strip().lower(),
        "port": port,
        "enabled": not _is_disabled(row),
    }


def _host_part(value: Any) -> str:
    """`192.168.88.1/24` -> `192.168.88.1` (returns "" when unusable)."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    candidate = raw.split("/", 1)[0]
    try:
        return str(ip_address(candidate))
    except ValueError:
        return ""


def _prefix_length(value: Any) -> int:
    raw = str(value or "").strip()
    if "/" in raw:
        suffix = raw.rsplit("/", 1)[1]
        if suffix.isdigit():
            return int(suffix)
    return 24
