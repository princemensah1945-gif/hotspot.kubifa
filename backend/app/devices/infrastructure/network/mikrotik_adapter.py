"""MikroTik secondary adapter (hexagonal port + two implementations).

`MikroTikPort` is the port the health gate talks to. Two adapters implement it:

  * `MikroTikBinaryAdapter` - RouterOS binary API on 8728/8729 via librouteros.
  * `MikroTikRestAdapter`   - RouterOS 7 REST API on 80/443 via httpx.

`MikroTikAdapterFactory` picks one from `device.protocol`, so the use cases never
branch on transport. Every third-party exception is translated into the domain
errors (`DeviceConnectError`, `DeviceAuthenticationError`, `DeviceApiError`)
before it leaves this module.
"""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, Any, Callable, Protocol, runtime_checkable
from urllib.parse import quote

from app.devices.domain.entities.device import Device
from app.devices.domain.exceptions import (
    DeviceApiError,
    DeviceAuthenticationError,
    DeviceConnectError,
)
from app.core.config import Settings, get_settings
from app.shared.bandwidth import normalise_mbps, router_rate

if TYPE_CHECKING:  # pragma: no cover - typing only
    import httpx

try:  # pragma: no cover - exercised through the adapters themselves
    import httpx as _httpx
except ModuleNotFoundError:  # pragma: no cover - image without the dependency
    _httpx = None  # type: ignore[assignment]

try:  # pragma: no cover
    from librouteros import connect as _librouteros_connect
    from librouteros.exceptions import FatalError as _RouterOsFatal
    from librouteros.exceptions import TrapError as _RouterOsTrap
except ModuleNotFoundError:  # pragma: no cover

    class _RouterOsFatal(Exception):  # type: ignore[no-redef]
        """Placeholder so the module imports without librouteros installed."""

    class _RouterOsTrap(Exception):  # type: ignore[no-redef]
        """Placeholder so the module imports without librouteros installed."""

    _librouteros_connect = None  # type: ignore[assignment]


_TLS_PORTS = frozenset({443, 8443})

logger = logging.getLogger(__name__)

# RouterOS accepts PCQ queue-type limits either with a `KiB` suffix or as plain
# bytes, and current v7 builds accept `pcq-rate=0` while older ones want the
# property omitted. Rather than assuming one syntax, the first variant the
# router accepts is remembered (per process) and logged - the others stay as a
# verified fallback.
_PCQ_SYNTAX: str | None = None


def _pcq_payload_variants(
    *,
    name: str,
    classifier: str,
    rate_mbps: float,
    limit_kib: int,
    total_limit_kib: int,
) -> list[tuple[str, dict[str, str]]]:
    """Candidate `/queue/type` payloads, most likely syntax first."""
    rate = max(0.0, normalise_mbps(rate_mbps))
    limit = max(1, int(limit_kib))
    total = max(1, int(total_limit_kib))

    suffix = {
        "name": name,
        "kind": "pcq",
        "pcq-classifier": classifier,
        "pcq-limit": f"{limit}KiB",
        "pcq-total-limit": f"{total}KiB",
        "pcq-rate": router_rate(rate) if rate > 0 else "0",
    }
    numeric = {
        "name": name,
        "kind": "pcq",
        "pcq-classifier": classifier,
        "pcq-limit": str(limit * 1024),
        "pcq-total-limit": str(total * 1024),
        "pcq-rate": (
            str(int(round(rate * 1_000_000))) if rate > 0 else "0"
        ),
    }
    omitted = dict(numeric)
    omitted.pop("pcq-rate", None)

    variants: list[tuple[str, dict[str, str]]] = [
        ("suffix", suffix),
        ("numeric", numeric),
    ]
    if rate == 0:
        variants.append(("numeric-no-rate", omitted))
    if _PCQ_SYNTAX is not None:
        variants.sort(key=lambda item: 0 if item[0] == _PCQ_SYNTAX else 1)
    return variants


def _provision_pcq_queue_type(
    *,
    name: str,
    classifier: str,
    rate_mbps: float,
    limit_kib: int,
    total_limit_kib: int,
    upsert: Callable[[dict[str, str]], None],
    read_rows: Callable[[], list[dict[str, Any]]],
) -> bool:
    """Upsert one PCQ queue type, probing the syntax the router accepts.

    RouterOS `/queue type` has no `comment` property, so it is never sent -
    the payload only carries name/kind/classifier and the PCQ limits.
    """
    global _PCQ_SYNTAX
    attempts: list[str] = []
    for label, payload in _pcq_payload_variants(
        name=name,
        classifier=classifier,
        rate_mbps=rate_mbps,
        limit_kib=limit_kib,
        total_limit_kib=total_limit_kib,
    ):
        body = {key: value for key, value in payload.items() if key != "comment"}
        try:
            upsert(body)
        except DeviceApiError as exc:
            attempts.append(f"{label}: {exc}")
            continue
        if _PCQ_SYNTAX != label:
            _PCQ_SYNTAX = label
            logger.info(
                "RouterOS accepted the %s syntax for PCQ queue type %s",
                label,
                name,
            )
        return _queue_type_exists(read_rows(), name=name, classifier=classifier)
    logger.warning(
        "Could not create PCQ queue type %s on the router: %s",
        name,
        " | ".join(attempts) or "no syntax variant accepted",
    )
    return False


def _queue_type_exists(
    rows: list[dict[str, Any]], *, name: str, classifier: str | None = None
) -> bool:
    for row in rows or []:
        if not isinstance(row, dict) or row.get("name") != name:
            continue
        if str(row.get("kind") or "").lower() != "pcq":
            continue
        if classifier:
            row_classifier = str(row.get("pcq-classifier") or "").lower()
            if row_classifier and row_classifier != classifier.lower():
                continue
        return True
    return False


def _as_int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


_DURATION_PART_RE = re.compile(r"(\d+(?:\.\d+)?)([wdhms])")
_HHMMSS_RE = re.compile(r"^(\d+):(\d{2}):(\d{2})$")
_DURATION_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def _duration_to_seconds(value: Any) -> int | None:
    """Parse RouterOS duration strings (`15s`, `5m`, `00:05:00`) to seconds."""
    text = str(value or "").strip().lower()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    clock = _HHMMSS_RE.match(text)
    if clock:
        return (
            int(clock.group(1)) * 3600
            + int(clock.group(2)) * 60
            + int(clock.group(3))
        )
    total = 0.0
    matched = False
    for amount, unit in _DURATION_PART_RE.findall(text):
        total += float(amount) * _DURATION_SECONDS[unit]
        matched = True
    return int(total) if matched else None


@runtime_checkable
class MikroTikPort(Protocol):
    """Everything the health gate and the session query need from a router."""

    def open(self) -> None:
        """Connect and authenticate; raises a `DeviceError` on failure."""
        ...

    def close(self) -> None: ...

    def identity(self) -> dict[str, Any]:
        """`/system/resource` - version, board name, CPU load."""
        ...

    def list_services(self) -> list[dict[str, Any]]:
        """`/ip/service` - which management services are enabled."""
        ...

    def list_ip_addresses(self) -> list[dict[str, Any]]:
        """`/ip/address` - the router's own local addresses."""
        ...

    def list_routes(self) -> list[dict[str, Any]]:
        """`/ip/route` - the router's routing table."""
        ...

    def list_hotspots(self) -> list[dict[str, Any]]:
        """`/ip/hotspot` - hotspot servers and their advertised subnets."""
        ...

    def list_interfaces(self) -> list[dict[str, Any]]:
        """`/interface` - physical and virtual interfaces with counters."""
        ...

    def license_level(self) -> int | None:
        """`/system/license` - RouterOS licence level (1-6)."""
        ...

    def system_clock(self) -> dict[str, Any]:
        """`/system/clock` - current date, time and time zone."""
        ...

    def list_ip_pools(self) -> list[dict[str, Any]]:
        """`/ip/pool` - address pools."""
        ...

    def list_dhcp_leases(self) -> list[dict[str, Any]]:
        """`/ip/dhcp-server/lease` - DHCP leases."""
        ...

    def list_dhcp_servers(self) -> list[dict[str, Any]]:
        """`/ip/dhcp-server` - DHCP server definitions."""
        ...

    def add_dhcp_lease(self, params: dict[str, str]) -> dict[str, Any]:
        """Create a static DHCP lease/reservation."""
        ...

    def remove_dhcp_lease(self, lease_id: str) -> None:
        """Delete one DHCP lease/reservation by RouterOS `.id`."""
        ...

    def list_arp(self) -> list[dict[str, Any]]:
        """`/ip/arp` - current ARP table entries."""
        ...

    def list_walled_garden(self) -> list[dict[str, Any]]:
        """`/ip/hotspot/walled-garden` - allowed/blocked destinations."""
        ...

    def add_walled_garden_rule(self, params: dict[str, str]) -> dict[str, Any]:
        """Create a walled-garden entry; returns the row RouterOS created."""
        ...

    def remove_walled_garden_rule(self, rule_id: str) -> None:
        """Delete a walled-garden entry by its RouterOS `.id`."""
        ...

    def list_wireless(self) -> list[dict[str, Any]]:
        """Wireless interfaces (`/interface/wifi`, v6 fallback `/interface/wireless`)."""
        ...

    def set_interface_disabled(self, interface_id: str, disabled: bool) -> None:
        """`/interface/set disabled=...` - the enable/disable toggle."""
        ...

    def list_files(self) -> list[dict[str, Any]]:
        """`/file` - the router's file system (used for backups)."""
        ...

    def create_backup(self, name: str) -> None:
        """`/system/backup/save` - writes `<name>.backup` to the flash root."""
        ...

    def remove_file(self, file_id: str) -> None:
        """`/file/remove` by RouterOS `.id`."""
        ...

    def list_logs(self) -> list[dict[str, Any]]:
        """`/log` - the router's log buffer (newest entries last)."""
        ...

    def list_active_sessions(self) -> list[dict[str, Any]]:
        """`/ip/hotspot/active` - live hotspot sessions."""
        ...

    def list_hotspot_hosts(self) -> list[dict[str, Any]]:
        """`/ip/hotspot/host` - hotspot host table entries (MAC presence)."""
        ...

    def list_simple_queues(self) -> list[dict[str, Any]]:
        """`/queue/simple` - live queues, used to verify CoA rate limits."""
        ...

    def ensure_simple_queue_limit(
        self,
        *,
        name: str,
        target: str,
        max_limit: str,
        comment: str,
        limit_bytes_total: int | None = None,
    ) -> bool:
        """Create or update one fallback `/queue/simple` rate-limit entry.

        `limit_bytes_total` sets RouterOS `limit-bytes-total`: a hard byte
        budget enforced by the router itself (traffic stops at the threshold).
        """
        ...

    def ensure_aggregate_queue(
        self,
        *,
        name: str,
        target: str,
        max_limit: str,
        queue_type: str,
        comment: str,
    ) -> bool:
        """Create/update the branch-wide PCQ/simple aggregate queue."""
        ...

    def list_queue_types(self) -> list[dict[str, Any]]:
        """`/queue/type` - queue types available on the router."""
        ...

    def ensure_pcq_queue_type(
        self,
        *,
        name: str,
        classifier: str,
        rate_mbps: float,
        limit_kib: int,
        total_limit_kib: int,
    ) -> bool:
        """Create/update one PCQ `/queue/type` entry (idempotent by name).

        `rate_mbps=0` means no per-user PCQ cap. The syntax that RouterOS
        accepts (KiB suffix vs bytes, `pcq-rate=0` vs omitted) is probed once
        and cached - see `_pcq_payload_variants`. `/queue/type` has no
        `comment` property, so no comment is ever sent.
        """
        ...

    def remove_queue_type(self, *, name: str) -> bool:
        """Delete a `/queue/type` entry by name; False when absent."""
        ...

    def remove_simple_queue(self, *, name: str, comment: str) -> int:
        """Delete `/queue/simple` rows matching the name or the comment."""
        ...

    def list_firewall_filters(self) -> list[dict[str, Any]]:
        """`/ip/firewall/filter` - firewall filter rules."""
        ...

    def ensure_firewall_filter(
        self,
        *,
        comment: str,
        params: dict[str, str],
        place_before: str | None = None,
    ) -> bool:
        """Create/update one firewall rule identified by its comment."""
        ...

    def remove_firewall_filter(self, *, comment: str) -> int:
        """Delete firewall rules with the exact comment; returns count."""
        ...

    def remove_firewall_filter_prefix(self, *, prefix: str) -> int:
        """Delete firewall rules whose comment starts with prefix."""
        ...

    def list_hotspot_user_profiles(self) -> list[dict[str, Any]]:
        """`/ip/hotspot/user/profile` - hotspot login profiles."""
        ...

    def list_hotspot_profiles(self) -> list[dict[str, Any]]:
        """`/ip/hotspot/profile` - hotspot server profiles."""
        ...

    def set_hotspot_profile_interim_update(
        self, *, name: str, interval_seconds: int
    ) -> bool:
        """Lower one hotspot server profile's `radius-interim-update`."""
        ...

    def ensure_hotspot_user_profile(
        self,
        *,
        name: str,
        shared_users: int,
        parent_queue: str | None = None,
    ) -> bool:
        """Create/update a hotspot profile with the required shared-users.

        `parent_queue` (e.g. `hotspot.kubifa`) makes RouterOS nest the dynamic
        per-user simple queues under the branch queue instead of `parent=none`.
        """
        ...

    def list_ip_bindings(self) -> list[dict[str, Any]]:
        """`/ip/hotspot/ip-binding` - bypassed/blocked/regular MAC entries."""
        ...

    def remove_active_session(self, active_id: str) -> None:
        """`/ip/hotspot/active/remove` - disconnect a live session by `.id`."""
        ...

    def add_ip_binding(self, params: dict[str, str]) -> dict[str, Any]:
        """Create an ip-binding entry; returns the row RouterOS created."""
        ...

    def set_ip_binding(self, binding_id: str, params: dict[str, str]) -> None:
        """`/ip/hotspot/ip-binding/set` - update an existing binding."""
        ...

    def remove_ip_binding(self, binding_id: str) -> None:
        """Delete an ip-binding entry by its RouterOS `.id`."""
        ...

    def ping(self, address: str, count: int) -> dict[str, Any]:
        """`/ping` executed *by the router* (WAN reachability check)."""
        ...


AdapterFactory = Callable[[Device], MikroTikPort]


# --------------------------------------------------------------------------- #
# Binary API (librouteros)
# --------------------------------------------------------------------------- #
class MikroTikBinaryAdapter:
    """RouterOS binary API (`protocol = binary`, default port 8728)."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        timeout: float = 8.0,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._timeout = timeout
        self._api: Any = None

    # --------------------------------------------------------------- lifecycle
    def open(self) -> None:
        if self._api is not None:
            return
        if _librouteros_connect is None:  # pragma: no cover
            raise DeviceConnectError(
                "librouteros is not installed in this image; rebuild the backend."
            )
        try:
            self._api = _librouteros_connect(
                username=self._username,
                password=self._password,
                host=self._host,
                port=self._port,
                timeout=self._timeout,
            )
        except _RouterOsTrap as exc:
            raise DeviceAuthenticationError(str(exc) or None) from exc
        except _RouterOsFatal as exc:
            raise DeviceApiError(str(exc) or None) from exc
        except OSError as exc:
            raise DeviceConnectError(
                f"Cannot open {self._host}:{self._port}: {exc}"
            ) from exc

    def close(self) -> None:
        api, self._api = self._api, None
        if api is None:
            return
        try:
            api.close()
        except Exception:  # noqa: BLE001 - closing must never raise
            pass

    # ------------------------------------------------------------------ reads
    def identity(self) -> dict[str, Any]:
        rows = self._read("system", "resource")
        return rows[0] if rows else {}

    def list_services(self) -> list[dict[str, Any]]:
        return self._read("ip", "service")

    def list_ip_addresses(self) -> list[dict[str, Any]]:
        return self._read("ip", "address")

    def list_routes(self) -> list[dict[str, Any]]:
        return self._read("ip", "route")

    def list_hotspots(self) -> list[dict[str, Any]]:
        return self._read("ip", "hotspot")

    def list_interfaces(self) -> list[dict[str, Any]]:
        return self._read("interface")

    def license_level(self) -> int | None:
        rows = self._read("system", "license")
        return _as_int(rows[0].get("nlevel")) if rows else None

    def system_clock(self) -> dict[str, Any]:
        rows = self._read("system", "clock")
        return rows[0] if rows else {}

    def list_ip_pools(self) -> list[dict[str, Any]]:
        return self._read("ip", "pool")

    def list_dhcp_leases(self) -> list[dict[str, Any]]:
        return self._read("ip", "dhcp-server", "lease")

    def list_dhcp_servers(self) -> list[dict[str, Any]]:
        return self._read("ip", "dhcp-server")

    def add_dhcp_lease(self, params: dict[str, str]) -> dict[str, Any]:
        rows = self._command("/ip/dhcp-server/lease/add", params=params)
        if not rows:
            return {}
        created = dict(rows[0])
        if ".id" not in created and "ret" in created:
            created[".id"] = created.pop("ret")
        return created

    def remove_dhcp_lease(self, lease_id: str) -> None:
        self._command("/ip/dhcp-server/lease/remove", params={".id": lease_id})

    def list_arp(self) -> list[dict[str, Any]]:
        return self._read("ip", "arp")

    def list_walled_garden(self) -> list[dict[str, Any]]:
        return self._read("ip", "hotspot", "walled-garden")

    def add_walled_garden_rule(self, params: dict[str, str]) -> dict[str, Any]:
        rows = self._command("/ip/hotspot/walled-garden/add", params=params)
        if not rows:
            return {}
        # `/add` only echoes `=ret=*1A`; expose it as `.id` so the caller can
        # read the row back and delete it later.
        created = dict(rows[0])
        if ".id" not in created and "ret" in created:
            created[".id"] = created.pop("ret")
        return created

    def remove_walled_garden_rule(self, rule_id: str) -> None:
        self._command("/ip/hotspot/walled-garden/remove", params={".id": rule_id})

    def list_wireless(self) -> list[dict[str, Any]]:
        # v7 uses the `wifi` package; v6 (and v7 with the legacy package) uses
        # `wireless`. A router without either menu returns an empty list.
        for menu in (("interface", "wifi"), ("interface", "wireless")):
            try:
                return self._read(*menu)
            except DeviceApiError:
                continue
        return []

    def set_interface_disabled(self, interface_id: str, disabled: bool) -> None:
        self._command(
            "/interface/set",
            params={".id": interface_id, "disabled": "true" if disabled else "false"},
        )

    def list_files(self) -> list[dict[str, Any]]:
        return self._read("file")

    def create_backup(self, name: str) -> None:
        self._command("/system/backup/save", params={"name": name})

    def remove_file(self, file_id: str) -> None:
        self._command("/file/remove", params={".id": file_id})

    def list_logs(self) -> list[dict[str, Any]]:
        return self._read("log")

    def list_active_sessions(self) -> list[dict[str, Any]]:
        return self._read("ip", "hotspot", "active")

    def list_hotspot_hosts(self) -> list[dict[str, Any]]:
        return self._read("ip", "hotspot", "host")

    def list_simple_queues(self) -> list[dict[str, Any]]:
        return self._read("queue", "simple")

    def ensure_simple_queue_limit(
        self,
        *,
        name: str,
        target: str,
        max_limit: str,
        comment: str,
        limit_bytes_total: int | None = None,
    ) -> bool:
        rows = self.list_simple_queues()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict)
                and (row.get("name") == name or row.get("comment") == comment)
            ),
            None,
        )
        payload = {
            "target": target,
            "max-limit": max_limit,
            "comment": comment,
        }
        if limit_bytes_total is not None:
            payload["limit-bytes-total"] = str(max(0, int(limit_bytes_total)))
        if existing is not None:
            queue_id = existing.get(".id") or existing.get("id")
            if queue_id:
                self._command(
                    "/queue/simple/set",
                    params={".id": str(queue_id), **payload},
                )
                return True
        self._command(
            "/queue/simple/add",
            params={"name": name, **payload},
        )
        return True

    def ensure_aggregate_queue(
        self,
        *,
        name: str,
        target: str,
        max_limit: str,
        queue_type: str,
        comment: str,
    ) -> bool:
        rows = self.list_simple_queues()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict)
                and (row.get("name") == name or row.get("comment") == comment)
            ),
            None,
        )
        payload = {
            "name": name,
            "target": target,
            "max-limit": max_limit,
            "queue": queue_type,
            "comment": comment,
        }
        if existing is not None:
            queue_id = existing.get(".id") or existing.get("id")
            if queue_id:
                self._command(
                    "/queue/simple/set",
                    params={".id": str(queue_id), **payload},
                )
                return True
        self._command("/queue/simple/add", params=payload)
        return True

    # --------------------------------------------------------- queue types --
    def list_queue_types(self) -> list[dict[str, Any]]:
        return self._read("queue", "type")

    def _upsert_queue_type(self, payload: dict[str, str]) -> None:
        # `/queue type` has no `comment` property; never send it.
        clean = {key: value for key, value in payload.items() if key != "comment"}
        rows = self.list_queue_types()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict) and row.get("name") == clean.get("name")
            ),
            None,
        )
        if existing is not None:
            type_id = existing.get(".id") or existing.get("id")
            if type_id:
                # `name` and `kind` are creation-only; the update sends just
                # the classifier + PCQ limit/rate settings.
                update = {
                    key: value
                    for key, value in clean.items()
                    if key not in ("name", "kind")
                }
                self._command(
                    "/queue/type/set",
                    params={".id": str(type_id), **update},
                )
                return
        self._command("/queue/type/add", params=clean)

    def ensure_pcq_queue_type(
        self,
        *,
        name: str,
        classifier: str,
        rate_mbps: float,
        limit_kib: int,
        total_limit_kib: int,
    ) -> bool:
        return _provision_pcq_queue_type(
            name=name,
            classifier=classifier,
            rate_mbps=rate_mbps,
            limit_kib=limit_kib,
            total_limit_kib=total_limit_kib,
            upsert=self._upsert_queue_type,
            read_rows=self.list_queue_types,
        )

    def remove_queue_type(self, *, name: str) -> bool:
        removed = False
        for row in self.list_queue_types():
            if not isinstance(row, dict) or row.get("name") != name:
                continue
            type_id = row.get(".id") or row.get("id")
            if not type_id:
                continue
            self._command("/queue/type/remove", params={".id": str(type_id)})
            removed = True
        return removed

    def remove_simple_queue(self, *, name: str, comment: str) -> int:
        removed = 0
        for row in self.list_simple_queues():
            if not isinstance(row, dict):
                continue
            if row.get("name") != name and row.get("comment") != comment:
                continue
            queue_id = row.get(".id") or row.get("id")
            if not queue_id:
                continue
            self._command(
                "/queue/simple/remove", params={".id": str(queue_id)}
            )
            removed += 1
        return removed

    def list_firewall_filters(self) -> list[dict[str, Any]]:
        return self._read("ip", "firewall", "filter")

    def ensure_firewall_filter(
        self,
        *,
        comment: str,
        params: dict[str, str],
        place_before: str | None = None,
    ) -> bool:
        rows = self.list_firewall_filters()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict) and row.get("comment") == comment
            ),
            None,
        )
        requested_before = (
            place_before
            or params.get("place-before")
            or None
        )
        payload = {
            key: value
            for key, value in params.items()
            if key != "place-before"
        }
        payload["comment"] = comment
        if existing is not None:
            rule_id = existing.get(".id") or existing.get("id")
            if rule_id:
                self._command(
                    "/ip/firewall/filter/set",
                    params={".id": str(rule_id), **payload},
                )
                self._move_filter_before(
                    rows,
                    rule_id=str(rule_id),
                    place_before=requested_before,
                )
                return True
        add_payload = dict(payload)
        if requested_before:
            add_payload["place-before"] = str(requested_before)
        self._command("/ip/firewall/filter/add", params=add_payload)
        return True

    def _move_filter_before(
        self,
        rows: list[dict[str, Any]],
        *,
        rule_id: str,
        place_before: str | None,
    ) -> None:
        if not place_before or rule_id == str(place_before):
            return
        ids = [
            str(row.get(".id") or row.get("id") or "")
            for row in rows
            if isinstance(row, dict)
        ]
        if rule_id not in ids or str(place_before) not in ids:
            return
        if ids.index(rule_id) < ids.index(str(place_before)):
            return
        self._command(
            "/ip/firewall/filter/move",
            params={"numbers": rule_id, "destination": str(place_before)},
        )

    def remove_firewall_filter(self, *, comment: str) -> int:
        rows = self.list_firewall_filters()
        removed = 0
        for row in rows:
            if not isinstance(row, dict) or row.get("comment") != comment:
                continue
            rule_id = row.get(".id") or row.get("id")
            if not rule_id:
                continue
            self._command(
                "/ip/firewall/filter/remove", params={".id": str(rule_id)}
            )
            removed += 1
        return removed

    def remove_firewall_filter_prefix(self, *, prefix: str) -> int:
        rows = self.list_firewall_filters()
        removed = 0
        for row in rows:
            if not isinstance(row, dict):
                continue
            if not str(row.get("comment") or "").startswith(prefix):
                continue
            rule_id = row.get(".id") or row.get("id")
            if not rule_id:
                continue
            self._command(
                "/ip/firewall/filter/remove", params={".id": str(rule_id)}
            )
            removed += 1
        return removed

    def list_hotspot_user_profiles(self) -> list[dict[str, Any]]:
        return self._read("ip", "hotspot", "user", "profile")

    def list_hotspot_profiles(self) -> list[dict[str, Any]]:
        return self._read("ip", "hotspot", "profile")

    def set_hotspot_profile_interim_update(
        self, *, name: str, interval_seconds: int
    ) -> bool:
        desired = max(1, int(interval_seconds))
        rows = self.list_hotspot_profiles()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict) and row.get("name") == name
            ),
            None,
        )
        if existing is None:
            return False
        current = _duration_to_seconds(existing.get("radius-interim-update"))
        if current is not None and 0 < current <= desired:
            return True
        profile_id = existing.get(".id") or existing.get("id")
        if not profile_id:
            return False
        self._command(
            "/ip/hotspot/profile/set",
            params={
                ".id": str(profile_id),
                "radius-interim-update": f"{desired}s",
            },
        )
        updated = next(
            (
                row
                for row in self.list_hotspot_profiles()
                if isinstance(row, dict) and row.get("name") == name
            ),
            None,
        )
        actual = _duration_to_seconds(
            updated.get("radius-interim-update") if updated else None
        )
        return actual is not None and 0 < actual <= desired

    def ensure_hotspot_user_profile(
        self,
        *,
        name: str,
        shared_users: int,
        parent_queue: str | None = None,
    ) -> bool:
        rows = self.list_hotspot_user_profiles()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict) and row.get("name") == name
            ),
            None,
        )
        payload = {"shared-users": str(max(1, int(shared_users)))}
        if parent_queue:
            payload["parent-queue"] = parent_queue
        if existing is not None:
            profile_id = existing.get(".id") or existing.get("id")
            if profile_id:
                self._command(
                    "/ip/hotspot/user/profile/set",
                    params={".id": str(profile_id), **payload},
                )
        else:
            self._command(
                "/ip/hotspot/user/profile/add",
                params={"name": name, **payload},
            )
        return any(
            isinstance(row, dict)
            and row.get("name") == name
            and str(row.get("shared-users")) == payload["shared-users"]
            and (
                not parent_queue
                or str(row.get("parent-queue") or "").strip() == parent_queue
            )
            for row in self.list_hotspot_user_profiles()
        )

    def list_ip_bindings(self) -> list[dict[str, Any]]:
        return self._read("ip", "hotspot", "ip-binding")

    def remove_active_session(self, active_id: str) -> None:
        self._command("/ip/hotspot/active/remove", params={".id": active_id})

    def add_ip_binding(self, params: dict[str, str]) -> dict[str, Any]:
        rows = self._command("/ip/hotspot/ip-binding/add", params=params)
        if not rows:
            return {}
        created = dict(rows[0])
        if ".id" not in created and "ret" in created:
            created[".id"] = created.pop("ret")
        return created

    def set_ip_binding(self, binding_id: str, params: dict[str, str]) -> None:
        payload = {".id": binding_id}
        payload.update(params)
        self._command("/ip/hotspot/ip-binding/set", params=payload)

    def remove_ip_binding(self, binding_id: str) -> None:
        self._command("/ip/hotspot/ip-binding/remove", params={".id": binding_id})

    def ping(self, address: str, count: int) -> dict[str, Any]:
        rows = self._command("/ping", address=address, count=str(count))
        summary: dict[str, Any] = {}
        replies = 0
        for row in rows:
            if "received" in row or "sent" in row:
                summary.update(row)
            if row.get("time") or str(row.get("status", "")).lower() == "success":
                replies += 1
        summary.setdefault("sent", count)
        summary.setdefault("received", replies)
        summary.setdefault("status", "success" if replies else "timeout")
        return summary

    # ---------------------------------------------------------------- helpers
    def _read(self, *path: str) -> list[dict[str, Any]]:
        """Iterate a menu, e.g. `_read("ip", "address")`.

        The RouterOS raw API has no implicit `print` (unlike the CLI), so reads
        must go through `api.path(...)`, which librouteros maps to the menu.
        """
        if self._api is None:
            raise DeviceConnectError("The API session is not open.")
        try:
            return [dict(row) for row in self._api.path(*path)]
        except _RouterOsTrap as exc:
            raise DeviceApiError(f"/{'/'.join(path)}: {exc}") from exc
        except _RouterOsFatal as exc:
            raise DeviceConnectError(str(exc) or None) from exc
        except OSError as exc:
            raise DeviceConnectError(
                f"Connection to {self._host}:{self._port} lost: {exc}"
            ) from exc

    def _command(
        self,
        command: str,
        params: dict[str, str] | None = None,
        **kwargs: str,
    ) -> list[dict[str, Any]]:
        """Run a RouterOS command such as `/ping` and collect its replies."""
        if self._api is None:
            raise DeviceConnectError("The API session is not open.")
        payload: dict[str, str] = dict(params or {})
        payload.update(kwargs)
        try:
            return [dict(row) for row in self._api(command, **payload)]
        except _RouterOsTrap as exc:
            raise DeviceApiError(f"{command}: {exc}") from exc
        except _RouterOsFatal as exc:
            raise DeviceConnectError(str(exc) or None) from exc
        except OSError as exc:
            raise DeviceConnectError(
                f"Connection to {self._host}:{self._port} lost: {exc}"
            ) from exc


# --------------------------------------------------------------------------- #
# REST API (httpx)
# --------------------------------------------------------------------------- #
class MikroTikRestAdapter:
    """RouterOS 7 REST API (`protocol = rest`, port 80 or 443)."""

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
        # Routers ship self-signed certificates; the admin already trusts the
        # host IP it typed into the dashboard.
        self._verify_tls = verify_tls
        self._client: "httpx.Client | None" = None

    @property
    def _scheme(self) -> str:
        return "https" if self._port in _TLS_PORTS else "http"

    # --------------------------------------------------------------- lifecycle
    def open(self) -> None:
        if self._client is not None:
            return
        if _httpx is None:  # pragma: no cover
            raise DeviceConnectError(
                "httpx is not installed in this image; rebuild the backend."
            )
        self._client = _httpx.Client(
            base_url=f"{self._scheme}://{self._host}:{self._port}/rest",
            auth=(self._username, self._password),
            timeout=self._timeout,
            verify=self._verify_tls,
            follow_redirects=False,
        )
        # REST has no session: authentication happens per request, so identity
        # doubles as the login probe.
        self.identity()

    def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            client.close()

    # ------------------------------------------------------------------ reads
    def identity(self) -> dict[str, Any]:
        rows = self._request("GET", "/system/resource")
        return rows[0] if rows else {}

    def list_services(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/service")

    def list_ip_addresses(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/address")

    def list_routes(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/route")

    def list_hotspots(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/hotspot")

    def list_interfaces(self) -> list[dict[str, Any]]:
        return self._request("GET", "/interface")

    def license_level(self) -> int | None:
        rows = self._request("GET", "/system/license")
        return _as_int(rows[0].get("nlevel")) if rows else None

    def system_clock(self) -> dict[str, Any]:
        rows = self._request("GET", "/system/clock")
        return rows[0] if rows else {}

    def list_ip_pools(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/pool")

    def list_dhcp_leases(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/dhcp-server/lease")

    def list_dhcp_servers(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/dhcp-server")

    def add_dhcp_lease(self, params: dict[str, str]) -> dict[str, Any]:
        rows = self._request("PUT", "/ip/dhcp-server/lease", json=params)
        return rows[0] if rows else {}

    def remove_dhcp_lease(self, lease_id: str) -> None:
        self._request(
            "POST", "/ip/dhcp-server/lease/remove", json={".id": lease_id}
        )

    def list_arp(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/arp")

    def list_walled_garden(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/hotspot/walled-garden")

    def add_walled_garden_rule(self, params: dict[str, str]) -> dict[str, Any]:
        # RouterOS REST adds with PUT (POST means "run command") and answers
        # 400 "no such command" if POST is used on a menu.
        rows = self._request(
            "PUT", "/ip/hotspot/walled-garden", json=params
        )
        return rows[0] if rows else {}

    def remove_walled_garden_rule(self, rule_id: str) -> None:
        # RouterOS ids look like `*1`; escaping the asterisk makes the router
        # answer 400 "missing or invalid resource identifier".
        self._request(
            "DELETE", f"/ip/hotspot/walled-garden/{quote(rule_id, safe='*')}"
        )

    def list_wireless(self) -> list[dict[str, Any]]:
        for path in ("/interface/wifi", "/interface/wireless"):
            try:
                return self._request("GET", path)
            except DeviceApiError:
                continue
        return []

    def set_interface_disabled(self, interface_id: str, disabled: bool) -> None:
        self._request(
            "PATCH",
            f"/interface/{quote(interface_id, safe='*')}",
            json={"disabled": "true" if disabled else "false"},
        )

    def list_files(self) -> list[dict[str, Any]]:
        return self._request("GET", "/file")

    def create_backup(self, name: str) -> None:
        self._request("POST", "/system/backup/save", json={"name": name})

    def remove_file(self, file_id: str) -> None:
        self._request("POST", "/file/remove", json={".id": file_id})

    def list_logs(self) -> list[dict[str, Any]]:
        return self._request("GET", "/log")

    def list_active_sessions(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/hotspot/active")

    def list_hotspot_hosts(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/hotspot/host")

    def list_simple_queues(self) -> list[dict[str, Any]]:
        return self._request("GET", "/queue/simple")

    def ensure_simple_queue_limit(
        self,
        *,
        name: str,
        target: str,
        max_limit: str,
        comment: str,
        limit_bytes_total: int | None = None,
    ) -> bool:
        rows = self.list_simple_queues()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict)
                and (row.get("name") == name or row.get("comment") == comment)
            ),
            None,
        )
        payload = {
            "name": name,
            "target": target,
            "max-limit": max_limit,
            "comment": comment,
        }
        if limit_bytes_total is not None:
            payload["limit-bytes-total"] = str(max(0, int(limit_bytes_total)))
        if existing is not None:
            queue_id = existing.get(".id") or existing.get("id")
            if queue_id:
                self._request(
                    "PATCH",
                    f"/queue/simple/{quote(str(queue_id), safe='*')}",
                    json=payload,
                )
                return True
        self._request("PUT", "/queue/simple", json=payload)
        return True

    def ensure_aggregate_queue(
        self,
        *,
        name: str,
        target: str,
        max_limit: str,
        queue_type: str,
        comment: str,
    ) -> bool:
        rows = self.list_simple_queues()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict)
                and (row.get("name") == name or row.get("comment") == comment)
            ),
            None,
        )
        payload = {
            "name": name,
            "target": target,
            "max-limit": max_limit,
            "queue": queue_type,
            "comment": comment,
        }
        if existing is not None:
            queue_id = existing.get(".id") or existing.get("id")
            if queue_id:
                self._request(
                    "PATCH",
                    f"/queue/simple/{quote(str(queue_id), safe='*')}",
                    json=payload,
                )
                return True
        self._request("PUT", "/queue/simple", json=payload)
        return True

    # --------------------------------------------------------- queue types --
    def list_queue_types(self) -> list[dict[str, Any]]:
        return self._request("GET", "/queue/type")

    def _upsert_queue_type(self, payload: dict[str, str]) -> None:
        # `/queue type` has no `comment` property; never send it.
        clean = {key: value for key, value in payload.items() if key != "comment"}
        rows = self.list_queue_types()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict) and row.get("name") == clean.get("name")
            ),
            None,
        )
        if existing is not None:
            type_id = existing.get(".id") or existing.get("id")
            if type_id:
                # `name` and `kind` are creation-only; the update sends just
                # the classifier + PCQ limit/rate settings.
                update = {
                    key: value
                    for key, value in clean.items()
                    if key not in ("name", "kind")
                }
                self._request(
                    "PATCH",
                    f"/queue/type/{quote(str(type_id), safe='*')}",
                    json=update,
                )
                return
        self._request("PUT", "/queue/type", json=clean)

    def ensure_pcq_queue_type(
        self,
        *,
        name: str,
        classifier: str,
        rate_mbps: float,
        limit_kib: int,
        total_limit_kib: int,
    ) -> bool:
        return _provision_pcq_queue_type(
            name=name,
            classifier=classifier,
            rate_mbps=rate_mbps,
            limit_kib=limit_kib,
            total_limit_kib=total_limit_kib,
            upsert=self._upsert_queue_type,
            read_rows=self.list_queue_types,
        )

    def remove_queue_type(self, *, name: str) -> bool:
        removed = False
        for row in self.list_queue_types():
            if not isinstance(row, dict) or row.get("name") != name:
                continue
            type_id = row.get(".id") or row.get("id")
            if not type_id:
                continue
            self._request(
                "POST", "/queue/type/remove", json={".id": str(type_id)}
            )
            removed = True
        return removed

    def remove_simple_queue(self, *, name: str, comment: str) -> int:
        removed = 0
        for row in self.list_simple_queues():
            if not isinstance(row, dict):
                continue
            if row.get("name") != name and row.get("comment") != comment:
                continue
            queue_id = row.get(".id") or row.get("id")
            if not queue_id:
                continue
            self._request(
                "POST", "/queue/simple/remove", json={".id": str(queue_id)}
            )
            removed += 1
        return removed

    def list_firewall_filters(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/firewall/filter")

    def ensure_firewall_filter(
        self,
        *,
        comment: str,
        params: dict[str, str],
        place_before: str | None = None,
    ) -> bool:
        rows = self.list_firewall_filters()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict) and row.get("comment") == comment
            ),
            None,
        )
        requested_before = (
            place_before
            or params.get("place-before")
            or None
        )
        payload = {
            key: value
            for key, value in params.items()
            if key != "place-before"
        }
        payload["comment"] = comment
        if existing is not None:
            rule_id = existing.get(".id") or existing.get("id")
            if rule_id:
                self._request(
                    "PATCH",
                    f"/ip/firewall/filter/{quote(str(rule_id), safe='*')}",
                    json=payload,
                )
                self._move_filter_before(
                    rows,
                    rule_id=str(rule_id),
                    place_before=requested_before,
                )
                return True
        add_payload = dict(payload)
        if requested_before:
            add_payload["place-before"] = str(requested_before)
        self._request("PUT", "/ip/firewall/filter", json=add_payload)
        return True

    def _move_filter_before(
        self,
        rows: list[dict[str, Any]],
        *,
        rule_id: str,
        place_before: str | None,
    ) -> None:
        if not place_before or rule_id == str(place_before):
            return
        ids = [
            str(row.get(".id") or row.get("id") or "")
            for row in rows
            if isinstance(row, dict)
        ]
        if rule_id not in ids or str(place_before) not in ids:
            return
        if ids.index(rule_id) < ids.index(str(place_before)):
            return
        self._request(
            "POST",
            "/ip/firewall/filter/move",
            json={"numbers": rule_id, "destination": str(place_before)},
        )

    def remove_firewall_filter(self, *, comment: str) -> int:
        rows = self.list_firewall_filters()
        removed = 0
        for row in rows:
            if not isinstance(row, dict) or row.get("comment") != comment:
                continue
            rule_id = row.get(".id") or row.get("id")
            if not rule_id:
                continue
            self._request(
                "POST",
                "/ip/firewall/filter/remove",
                json={".id": str(rule_id)},
            )
            removed += 1
        return removed

    def remove_firewall_filter_prefix(self, *, prefix: str) -> int:
        rows = self.list_firewall_filters()
        removed = 0
        for row in rows:
            if not isinstance(row, dict):
                continue
            if not str(row.get("comment") or "").startswith(prefix):
                continue
            rule_id = row.get(".id") or row.get("id")
            if not rule_id:
                continue
            self._request(
                "POST",
                "/ip/firewall/filter/remove",
                json={".id": str(rule_id)},
            )
            removed += 1
        return removed

    def list_hotspot_user_profiles(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/hotspot/user/profile")

    def list_hotspot_profiles(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/hotspot/profile")

    def set_hotspot_profile_interim_update(
        self, *, name: str, interval_seconds: int
    ) -> bool:
        desired = max(1, int(interval_seconds))
        rows = self.list_hotspot_profiles()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict) and row.get("name") == name
            ),
            None,
        )
        if existing is None:
            return False
        current = _duration_to_seconds(existing.get("radius-interim-update"))
        if current is not None and 0 < current <= desired:
            return True
        profile_id = existing.get(".id") or existing.get("id")
        if not profile_id:
            return False
        self._request(
            "PATCH",
            f"/ip/hotspot/profile/{quote(str(profile_id), safe='*')}",
            json={"radius-interim-update": f"{desired}s"},
        )
        updated = next(
            (
                row
                for row in self.list_hotspot_profiles()
                if isinstance(row, dict) and row.get("name") == name
            ),
            None,
        )
        actual = _duration_to_seconds(
            updated.get("radius-interim-update") if updated else None
        )
        return actual is not None and 0 < actual <= desired

    def ensure_hotspot_user_profile(
        self,
        *,
        name: str,
        shared_users: int,
        parent_queue: str | None = None,
    ) -> bool:
        rows = self.list_hotspot_user_profiles()
        existing = next(
            (
                row
                for row in rows
                if isinstance(row, dict) and row.get("name") == name
            ),
            None,
        )
        payload = {"shared-users": str(max(1, int(shared_users)))}
        if parent_queue:
            payload["parent-queue"] = parent_queue
        if existing is not None:
            profile_id = existing.get(".id") or existing.get("id")
            if profile_id:
                self._request(
                    "PATCH",
                    f"/ip/hotspot/user/profile/{quote(str(profile_id), safe='*')}",
                    json=payload,
                )
        else:
            self._request(
                "PUT",
                "/ip/hotspot/user/profile",
                json={"name": name, **payload},
            )
        return any(
            isinstance(row, dict)
            and row.get("name") == name
            and str(row.get("shared-users")) == payload["shared-users"]
            and (
                not parent_queue
                or str(row.get("parent-queue") or "").strip() == parent_queue
            )
            for row in self.list_hotspot_user_profiles()
        )

    def list_ip_bindings(self) -> list[dict[str, Any]]:
        return self._request("GET", "/ip/hotspot/ip-binding")

    def remove_active_session(self, active_id: str) -> None:
        self._request("POST", "/ip/hotspot/active/remove", json={".id": active_id})

    def add_ip_binding(self, params: dict[str, str]) -> dict[str, Any]:
        # Same REST rule as the walled garden: PUT adds, POST runs a command.
        rows = self._request("PUT", "/ip/hotspot/ip-binding", json=params)
        return rows[0] if rows else {}

    def set_ip_binding(self, binding_id: str, params: dict[str, str]) -> None:
        self._request(
            "PATCH",
            f"/ip/hotspot/ip-binding/{quote(binding_id, safe='*')}",
            json=params,
        )

    def remove_ip_binding(self, binding_id: str) -> None:
        self._request(
            "POST", "/ip/hotspot/ip-binding/remove", json={".id": binding_id}
        )

    def ping(self, address: str, count: int) -> dict[str, Any]:
        # RouterOS REST runs `/ping` as a command; its parameters must be in
        # the JSON body (`=address=`/`=count=`), not the query string, or the
        # router answers HTTP 400 "missing =address=".
        rows = self._request(
            "POST",
            "/ping",
            json={"address": address, "count": str(count)},
        )
        for row in rows:
            if "received" in row or "sent" in row:
                return row
        replies = sum(1 for row in rows if row.get("time"))
        return {
            "sent": count,
            "received": replies,
            "status": "success" if replies else "timeout",
        }

    # ---------------------------------------------------------------- helpers
    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, str] | None = None,
        json: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        if self._client is None:
            raise DeviceConnectError("The API session is not open.")
        assert _httpx is not None  # narrowed by open()
        try:
            response = self._client.request(method, path, params=params, json=json)
        except (_httpx.ConnectError, _httpx.ConnectTimeout) as exc:
            raise DeviceConnectError(
                f"Cannot open {self._host}:{self._port}: {exc}"
            ) from exc
        except _httpx.HTTPError as exc:
            raise DeviceConnectError(
                f"Connection to {self._host}:{self._port} failed: {exc}"
            ) from exc

        if response.status_code in (401, 403):
            raise DeviceAuthenticationError()
        if response.status_code >= 400:
            raise DeviceApiError(
                f"{path}: HTTP {response.status_code} - {response.text[:200]}"
            )

        payload = self._json_payload(response, path)
        if isinstance(payload, dict):
            return [payload]
        if isinstance(payload, list):
            return [row for row in payload if isinstance(row, dict)]
        return []

    @staticmethod
    def _json_payload(response: "httpx.Response", path: str) -> Any:
        """Parse a RouterOS JSON body, tolerating non-UTF-8 file names.

        `GET /file` lists every file on disk and RouterOS emits the names
        verbatim, so one name carrying a stray byte (0x89 in the reported
        case) makes the whole body invalid UTF-8: `response.json()` raises
        `UnicodeDecodeError` and an otherwise fine listing becomes a 500.

        Bytes that cannot be decoded are replaced rather than fatal; the
        replacement only affects the displayed name, because file actions use
        the RouterOS `.id`, not the name.
        """
        if not response.content:
            return []
        try:
            return response.json()
        except (UnicodeDecodeError, json.JSONDecodeError):
            text = response.content.decode("utf-8", errors="replace")
            try:
                return json.loads(text)
            except json.JSONDecodeError as exc:
                content_type = response.headers.get("content-type", "unknown")
                raise DeviceApiError(
                    f"{path}: the router returned {content_type}, not JSON."
                ) from exc


# --------------------------------------------------------------------------- #
# Factory
# --------------------------------------------------------------------------- #
class MikroTikAdapterFactory:
    """Build the adapter that matches `device.protocol`.

    Injected into the health service as a plain callable, so the domain layer
    only sees `Callable[[Device], MikroTikPort]`.
    """

    def __init__(
        self, *, timeout_seconds: float = 8.0, verify_tls: bool = False
    ) -> None:
        self._timeout = timeout_seconds
        self._verify_tls = verify_tls

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "MikroTikAdapterFactory":
        settings = settings or get_settings()
        return cls(timeout_seconds=settings.device_api_timeout_seconds)

    def __call__(self, device: Device) -> MikroTikPort:
        if device.protocol == "rest":
            return MikroTikRestAdapter(
                host=device.host_ip,
                port=device.api_port,
                username=device.username,
                password=device.password,
                timeout=self._timeout,
                verify_tls=self._verify_tls,
            )
        return MikroTikBinaryAdapter(
            host=device.host_ip,
            port=device.api_port,
            username=device.username,
            password=device.password,
            timeout=self._timeout,
        )


def build_adapter(device: Device, settings: Settings | None = None) -> MikroTikPort:
    """Convenience entry point for one-off adapters (scripts, tests)."""
    return MikroTikAdapterFactory.from_settings(settings)(device)
