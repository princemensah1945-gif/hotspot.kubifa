"""RADIUS configuration aggregate."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from app.radius.domain.exceptions import InvalidRadiusConfig

ACTIVE = "ACTIVE"
UNREACHABLE = "UNREACHABLE"
UNKNOWN = "UNKNOWN"
STATUSES: frozenset[str] = frozenset({ACTIVE, UNREACHABLE, UNKNOWN})

_MAX_NAME_LENGTH = 120
_MAX_HOST_LENGTH = 253
_MAX_SECRET_LENGTH = 128

#: IP literal or DNS name (`freeradius` in compose is a host name).
_HOST_PATTERN = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$"
)


@dataclass(slots=True)
class RadiusConfig:
    name: str
    server_ip: str
    secret: str
    auth_port: int = 1812
    acct_port: int = 1813
    is_default: bool = False
    status: str = UNKNOWN
    last_checked: datetime | None = None
    id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.name = (self.name or "").strip()
        self.server_ip = (self.server_ip or "").strip()
        self.secret = self.secret or ""
        self.is_default = bool(self.is_default)
        self._validate()

    # ------------------------------------------------------------- validate --
    def _validate(self) -> None:
        if not self.name:
            raise InvalidRadiusConfig("Configuration name is required.")
        if len(self.name) > _MAX_NAME_LENGTH:
            raise InvalidRadiusConfig(
                f"Configuration name must be at most {_MAX_NAME_LENGTH} characters."
            )

        host = self.server_ip
        if not host or len(host) > _MAX_HOST_LENGTH or not _HOST_PATTERN.match(host):
            raise InvalidRadiusConfig(
                "Server address must be an IPv4/IPv6 literal or a host name."
            )

        if not 1 <= int(self.auth_port) <= 65535:
            raise InvalidRadiusConfig("Auth port must be between 1 and 65535.")
        if not 1 <= int(self.acct_port) <= 65535:
            raise InvalidRadiusConfig("Accounting port must be between 1 and 65535.")
        if len(self.secret) > _MAX_SECRET_LENGTH:
            raise InvalidRadiusConfig(
                f"The RADIUS secret must be at most {_MAX_SECRET_LENGTH} characters."
            )
        if self.status not in STATUSES:
            raise InvalidRadiusConfig(
                "Status must be one of: " + ", ".join(sorted(STATUSES)) + "."
            )

    # ----------------------------------------------------------- behaviour --
    @property
    def is_active(self) -> bool:
        return self.status == ACTIVE

    @property
    def has_secret(self) -> bool:
        return bool(self.secret.strip())

    def update(
        self,
        *,
        name: str | None = None,
        server_ip: str | None = None,
        secret: str | None = None,
        auth_port: int | None = None,
        acct_port: int | None = None,
    ) -> None:
        if name is not None:
            self.name = name
        if server_ip is not None:
            self.server_ip = server_ip
        if secret is not None:
            self.secret = secret
        if auth_port is not None:
            self.auth_port = int(auth_port)
        if acct_port is not None:
            self.acct_port = int(acct_port)
        self.__post_init__()

    def mark_status(self, status: str, checked_at: datetime) -> None:
        if status not in STATUSES:
            raise InvalidRadiusConfig("Unknown RADIUS status.")
        self.status = status
        self.last_checked = checked_at
