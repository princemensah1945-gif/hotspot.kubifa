"""NAS client entity.

One row of the standard FreeRADIUS `nas` table (`infra/mysql/init/
01-radiusschema.sql`). The table belongs to FreeRADIUS - its column names are
fixed by FreeRADIUS' own queries - so this entity mirrors the schema instead of
inventing a nicer model:

    id          int(10) auto_increment
    nasname     varchar(128)  router IP that FreeRADIUS matches the request from
    shortname   varchar(32)   branch name / id
    type        varchar(30)   'other'
    ports       int(5)
    secret      varchar(60)   shared secret, must match the router's config
    server      varchar(64)
    community   varchar(50)
    description varchar(200)  'MikroTik Router - <branch>'
"""

from __future__ import annotations

from dataclasses import dataclass

from app.devices.domain.entities.device import Device
from app.devices.domain.exceptions import InvalidDevice

_MAX_NASNAME_LENGTH = 128
_MAX_SHORTNAME_LENGTH = 32
_MAX_SECRET_LENGTH = 60
_MAX_DESCRIPTION_LENGTH = 200
_DEFAULT_DESCRIPTION = "RADIUS Client"


@dataclass(slots=True)
class NasClient:
    nasname: str
    id: int | None = None
    shortname: str | None = None
    type: str = "other"
    ports: int | None = None
    secret: str = ""
    server: str | None = None
    community: str | None = None
    description: str | None = _DEFAULT_DESCRIPTION

    def __post_init__(self) -> None:
        self.nasname = (self.nasname or "").strip()
        self.type = (self.type or "other").strip() or "other"
        self.secret = (self.secret or "").strip()
        if self.shortname is not None:
            self.shortname = self.shortname.strip()[:_MAX_SHORTNAME_LENGTH] or None
        if self.description is not None:
            self.description = (
                self.description.strip()[:_MAX_DESCRIPTION_LENGTH] or None
            )
        self._validate()

    def _validate(self) -> None:
        if not self.nasname:
            raise InvalidDevice("The NAS name (router IP) is required.")
        if len(self.nasname) > _MAX_NASNAME_LENGTH:
            raise InvalidDevice(
                f"The NAS name must be at most {_MAX_NASNAME_LENGTH} characters."
            )
        if len(self.secret) > _MAX_SECRET_LENGTH:
            raise InvalidDevice(
                f"The RADIUS secret must be at most {_MAX_SECRET_LENGTH} characters."
            )

    def matches_secret(self, secret: str) -> bool:
        return self.secret == (secret or "").strip()

    @classmethod
    def for_device(cls, device: Device) -> "NasClient":
        """Build the `nas` row that mirrors a device.

        Mapping is fixed by the Device Management spec:
        `nasname` = device host/discovered IP, `shortname` = branch,
        `secret` = device RADIUS secret, description names the branch.
        """
        branch_label = (device.branch_name or "").strip() or f"Branch {device.branch_id}"
        return cls(
            nasname=device.nas_address,
            shortname=branch_label,
            type="other",
            ports=device.api_port,
            secret=device.nas_secret,
            description=f"MikroTik Router - {branch_label}",
        )
