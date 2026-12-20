"""FreeRADIUS provisioning adapter.

Writes the three rows MikroTik's captive portal needs for a voucher:

  * `radcheck`     - `Auth-Type := Accept` (+ account Expiration)
  * `radreply`     - per-user rate limit and session timeout
  * `radusergroup` - membership of the snapshot-derived group

The RADIUS `User-Name` is the voucher's HIDDEN USERNAME (the last block of the
code), never the MAC address. Group attributes are upserted so a group shared
by many vouchers is only written once. Everything participates in the request
transaction: if the voucher state change rolls back, the RADIUS rows roll back
with it.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.vouchers.infrastructure.persistence.sqlalchemy.models import (
    RadCheckModel,
    RadGroupCheckModel,
    RadGroupReplyModel,
    RadReplyModel,
    RadUserGroupModel,
)
from app.vouchers.domain.entities.voucher import Voucher
from app.vouchers.domain.value_objects.mac_address import MacAddress

_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def _radius_expiration(value: datetime) -> str:
    """FreeRADIUS `Expiration` format: `Jan 25 2027 14:00:00`."""
    return (
        f"{_MONTHS[value.month - 1]} {value.day:02d} {value.year} "
        f"{value.hour:02d}:{value.minute:02d}:{value.second:02d}"
    )


class SqlRadiusProvisioner:
    def __init__(self, session: Session) -> None:
        self._session = session

    def provision(
        self, *, voucher: Voucher, mac: MacAddress, expires_at: datetime
    ) -> None:
        # RADIUS authorizes the hidden username; `mac` is only the device the
        # caller already bound to the voucher (kept in the signature so the
        # port stays device-aware).
        username = voucher.hidden_username

        # Idempotent: re-provisioning the same device replaces its attributes.
        self._session.execute(
            delete(RadUserGroupModel).where(RadUserGroupModel.username == username)
        )
        self._session.execute(
            delete(RadReplyModel).where(RadReplyModel.username == username)
        )
        self._session.execute(
            delete(RadCheckModel).where(RadCheckModel.username == username)
        )

        self._session.add_all(
            [
                RadCheckModel(
                    username=username,
                    attribute="Auth-Type",
                    op=":=",
                    value="Accept",
                ),
                RadCheckModel(
                    username=username,
                    attribute="Expiration",
                    op=":=",
                    value=_radius_expiration(expires_at),
                ),
                RadReplyModel(
                    username=username,
                    attribute="Mikrotik-Rate-Limit",
                    op="=",
                    value=self._rate_limit(voucher),
                ),
                RadReplyModel(
                    username=username,
                    attribute="Session-Timeout",
                    op="=",
                    value=str(voucher.duration_seconds),
                ),
                RadUserGroupModel(
                    username=username,
                    groupname=voucher.radius_group,
                    priority=1,
                ),
            ]
        )

        self._upsert_group_attribute(
            RadGroupReplyModel,
            groupname=voucher.radius_group,
            attribute="Mikrotik-Rate-Limit",
            op="=",
            value=self._rate_limit(voucher),
        )
        self._upsert_group_attribute(
            RadGroupCheckModel,
            groupname=voucher.radius_group,
            attribute="Simultaneous-Use",
            op=":=",
            value=str(voucher.max_devices),
        )

        self._session.flush()

    @staticmethod
    def _rate_limit(voucher: Voucher) -> str:
        """MikroTik format is `<upload>/<download>` in Mbps."""
        return f"{voucher.upload_speed_mbps}M/{voucher.download_speed_mbps}M"

    def _upsert_group_attribute(
        self,
        model: type[RadGroupReplyModel] | type[RadGroupCheckModel],
        *,
        groupname: str,
        attribute: str,
        op: str,
        value: str,
    ) -> None:
        existing = self._session.execute(
            select(model).where(
                model.groupname == groupname,
                model.attribute == attribute,
            )
        ).scalars().first()

        if existing is None:
            self._session.add(
                model(
                    groupname=groupname,
                    attribute=attribute,
                    op=op,
                    value=value,
                )
            )
        else:
            existing.op = op
            existing.value = value
