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

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.shared.crypto import get_secret_box
from app.vouchers.domain.entities.voucher import Voucher
from app.vouchers.domain.services.radius_limits import hotspot_profile_name
from app.vouchers.domain.value_objects.mac_address import MacAddress
from app.vouchers.infrastructure.persistence.sqlalchemy.models import (
    RadCheckModel,
    RadGroupCheckModel,
    RadGroupReplyModel,
    RadReplyModel,
    RadUserGroupModel,
    VoucherModel,
)

#: RADIUS reply attributes that encode a per-user byte allowance. They must
#: live on `radreply` (per voucher) only - never on a shared `radgroupreply`,
#: where they would overwrite each voucher's remaining allowance.
_DATA_CAP_ATTRIBUTES = (
    "Mikrotik-Total-Limit",
    "Mikrotik-Total-Limit-Gigawords",
)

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


def radius_expiration(value: datetime) -> str:
    """FreeRADIUS `Expiration` format: `Jan 25 2027 14:00:00`."""
    return (
        f"{_MONTHS[value.month - 1]} {value.day:02d} {value.year} "
        f"{value.hour:02d}:{value.minute:02d}:{value.second:02d}"
    )


class SqlRadiusProvisioner:
    def __init__(self, session: Session) -> None:
        self._session = session

    def provision(
        self,
        *,
        voucher: Voucher,
        mac: MacAddress,
        expires_at: datetime,
        session_timeout_seconds: int | None = None,
        remaining_bytes: int | None = None,
    ) -> None:
        username, password = voucher.ensure_radius_credentials()
        canonical_mac = str(mac)
        if voucher.data_limit_gb is not None and remaining_bytes is None:
            remaining_bytes = self._remaining_bytes(voucher, username)
        if voucher.id is not None:
            self._session.execute(
                update(VoucherModel)
                .where(VoucherModel.id == voucher.id)
                .values(
                    hidden_username=username,
                    radius_username=username,
                    radius_password_encrypted=get_secret_box().encrypt(password),
                )
            )

        # Idempotent: re-provisioning the same device replaces its attributes.
        # Mutate in the same global order as every background sweep:
        # radcheck -> radreply -> radusergroup -> radgroupreply.
        self._session.execute(
            delete(RadCheckModel).where(RadCheckModel.username == username)
        )
        self._session.execute(
            delete(RadReplyModel).where(RadReplyModel.username == username)
        )
        self._session.execute(
            delete(RadUserGroupModel).where(RadUserGroupModel.username == username)
        )

        reply_rows: list[RadReplyModel] = [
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
                value=str(
                    voucher.duration_seconds
                    if session_timeout_seconds is None
                    else max(0, int(session_timeout_seconds))
                ),
            ),
            # Selects the RouterOS hotspot profile provisioned with
            # shared-users=max_devices (per-MAC login policy).
            RadReplyModel(
                username=username,
                attribute="Mikrotik-Group",
                op="=",
                value=hotspot_profile_name(voucher.max_devices),
            ),
            # RouterOS should emit interim accounting far faster than the
            # 5m default so live DB totals track the router closely.
            RadReplyModel(
                username=username,
                attribute="Acct-Interim-Interval",
                op="=",
                value=str(max(1, int(get_settings().radius_interim_interval_seconds))),
            ),
        ]
        if voucher.idle_timeout_seconds is not None:
            reply_rows.append(
                RadReplyModel(
                    username=username,
                    attribute="Idle-Timeout",
                    op="=",
                    value=str(voucher.idle_timeout_seconds),
                )
            )
        if voucher.data_limit_gb is not None:
            for attribute, value in voucher.data_cap_radius_attributes_for(
                remaining_bytes
            ):
                reply_rows.append(
                    RadReplyModel(
                        username=username,
                        attribute=attribute,
                        op="=",
                        value=value,
                    )
                )

        self._session.add_all(
            [
                RadCheckModel(
                    username=username,
                    attribute="Cleartext-Password",
                    op=":=",
                    value=password,
                ),
                RadCheckModel(
                    username=username,
                    attribute="Calling-Station-Id",
                    op=":=",
                    value=canonical_mac,
                ),
                RadCheckModel(
                    username=username,
                    attribute="Expiration",
                    op=":=",
                    value=radius_expiration(expires_at),
                ),
                *reply_rows,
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
        if voucher.idle_timeout_seconds is not None:
            self._upsert_group_attribute(
                RadGroupReplyModel,
                groupname=voucher.radius_group,
                attribute="Idle-Timeout",
                op="=",
                value=str(voucher.idle_timeout_seconds),
            )
        # A shared group must never carry a full-cap byte limit: every voucher
        # has a different remaining allowance. Clean up legacy group rows so
        # only the per-voucher `radreply` rows decide the cap.
        self._session.execute(
            delete(RadGroupReplyModel).where(
                RadGroupReplyModel.groupname == voucher.radius_group,
                RadGroupReplyModel.attribute.in_(_DATA_CAP_ATTRIBUTES),
            )
        )
        self._upsert_group_attribute(
            RadGroupCheckModel,
            groupname=voucher.radius_group,
            attribute="Simultaneous-Use",
            op=":=",
            value=str(voucher.max_devices),
        )
        self._upsert_group_attribute(
            RadGroupReplyModel,
            groupname=voucher.radius_group,
            attribute="Mikrotik-Group",
            op="=",
            value=hotspot_profile_name(voucher.max_devices),
        )
        self._session.flush()

    def sync_binding_macs(
        self, *, username: str, mac_addresses: Sequence[str]
    ) -> None:
        """Replace Calling-Station-Id rows with the active binding set."""
        self._session.execute(
            delete(RadCheckModel).where(
                RadCheckModel.username == username,
                RadCheckModel.attribute == "Calling-Station-Id",
            )
        )
        canonical: list[str] = []
        for raw in mac_addresses or ():
            value = str(MacAddress.coerce(raw))
            if value not in canonical:
                canonical.append(value)
        for value in canonical:
            self._session.add(
                RadCheckModel(
                    username=username,
                    attribute="Calling-Station-Id",
                    op=":=",
                    value=value,
                )
            )
        self._session.flush()

    def _remaining_bytes(self, voucher: Voucher, username: str) -> int | None:
        """Remaining allowance for reprovision/reconnect from accounting."""
        cap = voucher.data_limit_bytes
        if cap is None:
            return None
        used = self._session.execute(
            text(
                """
                SELECT COALESCE(
                           SUM(COALESCE(acctinputoctets, 0)
                               + COALESCE(acctoutputoctets, 0)),
                           0
                       )
                  FROM radacct
                 WHERE username = :username
                """
            ),
            {"username": username},
        ).scalar_one()
        return max(0, cap - max(0, int(used or 0)))

    @staticmethod
    def _rate_limit(voucher: Voucher) -> str:
        """MikroTik format is `<upload>M/<download>M` plus optional burst/FUP."""
        return voucher.rate_limit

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
