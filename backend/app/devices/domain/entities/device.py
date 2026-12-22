"""Device aggregate root.

A device is a MikroTik router owned by a branch. It carries its own API
credentials (never the global MICROTIK_API_* env values), the RADIUS shared
secret that must be mirrored into the FreeRADIUS `nas` table, and everything
the 7-step health gate discovers about it.

Invariants enforced here, not in the router:
  * `host_ip` is a valid IP address.
  * `protocol` is one of the two transports the adapter layer implements.
  * `nas_secret` fits the FreeRADIUS `nas.secret` column (varchar(60)).
  * `status` / `radius_status` stay inside their documented vocabularies.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from ipaddress import ip_address
from typing import Any
from uuid import uuid4

from app.devices.domain.exceptions import InvalidDevice

ACTIVE = "ACTIVE"
INACTIVE = "INACTIVE"
UNREACHABLE = "UNREACHABLE"
DEVICE_STATUSES: frozenset[str] = frozenset({ACTIVE, INACTIVE, UNREACHABLE})

# Transport -> default port. `binary` is librouteros (8728/8729), `rest` is
# the RouterOS 7 REST API (80/443).
PROTOCOL_DEFAULT_PORTS: dict[str, int] = {"binary": 8728, "rest": 80}
PROTOCOLS: frozenset[str] = frozenset(PROTOCOL_DEFAULT_PORTS)

# RADIUS mirror state of the `nas` row.
RADIUS_PENDING = "PENDING"  # not verified yet
RADIUS_REGISTERED = "REGISTERED"  # row exists with the expected secret
RADIUS_MISMATCH = "MISMATCH"  # row exists, secret differs
RADIUS_MISSING = "MISSING"  # row absent
RADIUS_STATUSES: frozenset[str] = frozenset(
    {RADIUS_PENDING, RADIUS_REGISTERED, RADIUS_MISMATCH, RADIUS_MISSING}
)

# FreeRADIUS `nas.secret` is varchar(60).
_MAX_SECRET_LENGTH = 60
_MAX_USERNAME_LENGTH = 64

# Non-sequential identifier used in admin URLs (`/devices/<32 hex>`).
_MAX_PUBLIC_ID_LENGTH = 32
_PUBLIC_ID_RE = re.compile(
    rf"^[a-z0-9_]{{4,{_MAX_PUBLIC_ID_LENGTH}}}$"
)


@dataclass(slots=True)
class Device:
    id: int | None
    branch_id: int
    host_ip: str
    username: str
    # Plaintext *in memory only*. The persistence adapter seals it before it
    # reaches the database and opens it when the row is loaded.
    password: str = ""
    api_port: int = 8728
    protocol: str = "binary"
    os_version: str | None = None
    capacity: int | None = None
    # Shared secret for this NAS; mirrored into `nas.secret`.
    nas_secret: str = ""
    status: str = INACTIVE
    radius_status: str = RADIUS_PENDING
    last_check: datetime | None = None
    discovered_lan_ips: list[str] = field(default_factory=list)
    discovered_hotspot_addresses: list[str] = field(default_factory=list)
    discovered_services: list[dict[str, Any]] = field(default_factory=list)
    discovered_hotspot_subnets: list[dict[str, Any]] = field(default_factory=list)
    latency_ms: int | None = None
    # Denormalised branch name; only needed to build `nas.shortname` and
    # `nas.description`, never trusted for authorisation.
    branch_name: str | None = None
    # Stable, non-sequential identifier exposed in URLs and the UI. The
    # database primary key stays internal to the API and cross-context calls.
    public_id: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.host_ip = (self.host_ip or "").strip()
        self.username = (self.username or "").strip()
        self.protocol = (self.protocol or "binary").strip().lower()
        self.nas_secret = (self.nas_secret or "").strip()
        self.public_id = _normalise_public_id(self.public_id)
        self.discovered_lan_ips = list(self.discovered_lan_ips or [])
        self.discovered_hotspot_addresses = list(
            self.discovered_hotspot_addresses or []
        )
        self.discovered_services = list(self.discovered_services or [])
        self.discovered_hotspot_subnets = list(
            self.discovered_hotspot_subnets or []
        )
        if self.latency_ms is not None and self.latency_ms < 0:
            raise InvalidDevice("Latency cannot be negative.")
        self._validate()

    # ------------------------------------------------------------- validate --
    def _validate(self) -> None:
        try:
            self.host_ip = str(ip_address(self.host_ip))
        except ValueError as exc:
            raise InvalidDevice("Host IP must be a valid IP address.") from exc

        if not self.username:
            raise InvalidDevice("MikroTik API username is required.")
        if len(self.username) > _MAX_USERNAME_LENGTH:
            raise InvalidDevice(
                f"API username must be at most {_MAX_USERNAME_LENGTH} characters."
            )
        if self.protocol not in PROTOCOLS:
            raise InvalidDevice(
                "Protocol must be one of: " + ", ".join(sorted(PROTOCOLS)) + "."
            )
        if not 1 <= int(self.api_port) <= 65535:
            raise InvalidDevice("API port must be between 1 and 65535.")
        if self.capacity is not None and self.capacity < 0:
            raise InvalidDevice("Capacity cannot be negative.")
        if not _PUBLIC_ID_RE.match(self.public_id):
            raise InvalidDevice(
                "Public id must be 4-32 URL-safe lowercase characters "
                "(letters, digits or underscores)."
            )
        if len(self.nas_secret) > _MAX_SECRET_LENGTH:
            raise InvalidDevice(
                f"The RADIUS secret must be at most {_MAX_SECRET_LENGTH} characters "
                "(FreeRADIUS stores it in varchar(60))."
            )
        if self.status not in DEVICE_STATUSES:
            raise InvalidDevice(
                "Status must be one of: " + ", ".join(sorted(DEVICE_STATUSES)) + "."
            )
        if self.radius_status not in RADIUS_STATUSES:
            raise InvalidDevice(
                "RADIUS status must be one of: "
                + ", ".join(sorted(RADIUS_STATUSES))
                + "."
            )

    # ----------------------------------------------------------- behaviour --
    @property
    def is_active(self) -> bool:
        return self.status == ACTIVE

    @property
    def nas_address(self) -> str:
        """Address that identifies this NAS to FreeRADIUS.

        The registered `host_ip` is authoritative: it is the address the admin
        chose and the one the health gate proved reachable. FreeRADIUS matches
        the RADIUS request's *source* address against `nasname`, so the
        discovered LAN addresses stay available through `radius_candidates`
        for verification and for healing a row created under another address.
        """
        return self.host_ip

    @property
    def radius_candidates(self) -> list[str]:
        """Every address the `nas` row could legitimately be keyed by."""
        seen: list[str] = []
        for address in [self.host_ip, *self.discovered_lan_ips]:
            if address and address not in seen:
                seen.append(address)
        return seen

    def change(self, **changes: object) -> "Device":
        """Return a validated copy (dataclass `replace` re-runs `_validate`)."""
        return replace(self, **changes)

    def mark_checked(self, status: str, checked_at: datetime) -> None:
        self.status = status
        self.last_check = checked_at

    def mark_unreachable(self, checked_at: datetime) -> None:
        self.mark_checked(UNREACHABLE, checked_at)

    def deactivate(self) -> None:
        self.status = INACTIVE

    def set_os_version(self, version: str | None) -> None:
        candidate = (version or "").strip()
        if candidate and candidate != self.os_version:
            self.os_version = candidate

    def record_radius_status(self, radius_status: str) -> None:
        if radius_status not in RADIUS_STATUSES:
            raise InvalidDevice("Unknown RADIUS status.")
        self.radius_status = radius_status

    def apply_discovery(
        self,
        *,
        lan_ips: list[str],
        hotspot_addresses: list[str],
        services: list[dict[str, Any]],
        hotspot_subnets: list[dict[str, Any]] | None = None,
    ) -> None:
        """Replace the discovered snapshot.

        The probe reports the router's current state, so a shorter list is
        meaningful (an address was removed on the device) and must overwrite
        the previous one instead of being merged.
        """
        self.discovered_lan_ips = _dedupe(lan_ips)
        self.discovered_hotspot_addresses = _dedupe(hotspot_addresses)
        self.discovered_services = list(services)
        self.discovered_hotspot_subnets = _dedupe_subnets(hotspot_subnets or [])


def _dedupe_subnets(values: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    cleaned: list[dict[str, Any]] = []
    for item in values:
        if not isinstance(item, dict):
            continue
        subnet = str(item.get("subnet") or "").strip()
        if not subnet or subnet in seen:
            continue
        seen.add(subnet)
        cleaned.append(dict(item))
    return cleaned


def _dedupe(values: list[str]) -> list[str]:
    seen: list[str] = []
    for value in values:
        cleaned = (value or "").strip()
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
    return seen


def _normalise_public_id(value: str | None) -> str:
    """Generate or canonicalise the non-sequential device identifier."""
    candidate = (value or "").strip().lower()
    if not candidate:
        # 32 hex characters: URL-safe, non-sequential and collision-resistant.
        return uuid4().hex
    return candidate
