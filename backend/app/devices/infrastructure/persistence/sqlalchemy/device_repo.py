"""SQLAlchemy implementation of `DeviceRepository`.

The device API password is sealed here, at the persistence boundary: the entity
carries plaintext, the `devices.password_encrypted` column never does.
"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.branches.infrastructure.persistence.sqlalchemy.models import BranchModel
from app.devices.domain.entities.device import (
    ACTIVE,
    UNREACHABLE,
    Device,
)
from app.devices.domain.exceptions import (
    DeviceHostAlreadyRegistered,
    DeviceNotFound,
)
from app.devices.infrastructure.persistence.sqlalchemy.models import DeviceModel
from app.shared.crypto import SecretBox, get_secret_box


class SqlAlchemyDeviceRepository:
    def __init__(
        self, session: Session, secret_box: SecretBox | None = None
    ) -> None:
        self._session = session
        self._secrets = secret_box or get_secret_box()

    # ----------------------------------------------------------- mutations --
    def add(self, device: Device) -> Device:
        model = DeviceModel(
            public_id=device.public_id,
            branch_id=device.branch_id,
            host_ip=device.host_ip,
            api_port=device.api_port,
            protocol=device.protocol,
            os_version=device.os_version,
            username=device.username,
            password_encrypted=self._secrets.encrypt(device.password),
            capacity=device.capacity,
            nas_secret=device.nas_secret,
            status=device.status,
            radius_status=device.radius_status,
            last_check=device.last_check,
            discovered_lan_ips=list(device.discovered_lan_ips),
            discovered_hotspot_addresses=list(device.discovered_hotspot_addresses),
            discovered_services=list(device.discovered_services),
            discovered_hotspot_subnets=list(device.discovered_hotspot_subnets),
            latency_ms=device.latency_ms,
        )
        self._session.add(model)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise DeviceHostAlreadyRegistered() from exc
        return _to_entity(model, self._secrets, device.branch_name)

    def update(self, device: Device) -> Device:
        if device.id is None:
            raise DeviceNotFound()
        model = self._session.get(DeviceModel, device.id)
        if model is None:
            raise DeviceNotFound()

        # The entity always carries plaintext, so the row is re-sealed on every
        # write. An empty password means "keep the stored one".
        if device.password:
            model.password_encrypted = self._secrets.encrypt(device.password)

        model.branch_id = device.branch_id
        model.host_ip = device.host_ip
        model.api_port = device.api_port
        model.protocol = device.protocol
        model.os_version = device.os_version
        model.username = device.username
        model.capacity = device.capacity
        model.nas_secret = device.nas_secret
        model.status = device.status
        model.radius_status = device.radius_status
        model.last_check = device.last_check
        model.discovered_lan_ips = list(device.discovered_lan_ips)
        model.discovered_hotspot_addresses = list(
            device.discovered_hotspot_addresses
        )
        model.discovered_services = list(device.discovered_services)
        model.discovered_hotspot_subnets = list(
            device.discovered_hotspot_subnets
        )
        model.latency_ms = device.latency_ms
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise DeviceHostAlreadyRegistered() from exc
        return _to_entity(model, self._secrets, device.branch_name)

    def delete(self, device_id: int) -> None:
        model = self._session.get(DeviceModel, device_id)
        if model is None:
            raise DeviceNotFound()
        self._session.delete(model)
        self._session.flush()

    # ------------------------------------------------------------ queries ---
    def get(self, device_id: int) -> Device | None:
        model = self._session.get(DeviceModel, device_id)
        if model is None:
            return None
        return _to_entity(
            model, self._secrets, self._branch_names([model.branch_id]).get(model.branch_id)
        )

    def get_by_public_id(self, public_id: str) -> Device | None:
        reference = (public_id or "").strip().lower()
        if not reference:
            return None
        model = (
            self._session.execute(
                select(DeviceModel).where(DeviceModel.public_id == reference)
            )
            .scalars()
            .first()
        )
        if model is None:
            return None
        return _to_entity(
            model, self._secrets, self._branch_names([model.branch_id]).get(model.branch_id)
        )

    def get_by_host(self, host_ip: str) -> Device | None:
        model = (
            self._session.execute(
                select(DeviceModel).where(DeviceModel.host_ip == host_ip.strip())
            )
            .scalars()
            .first()
        )
        if model is None:
            return None
        return _to_entity(
            model, self._secrets, self._branch_names([model.branch_id]).get(model.branch_id)
        )

    def list(
        self,
        *,
        branch_id: int | None,
        status: str | None,
        search: str | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Device], int]:
        filters = []
        if branch_id is not None:
            filters.append(DeviceModel.branch_id == branch_id)
        if status:
            filters.append(DeviceModel.status == status)
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    DeviceModel.host_ip.like(pattern),
                    DeviceModel.public_id.like(pattern),
                    DeviceModel.username.like(pattern),
                    DeviceModel.os_version.like(pattern),
                )
            )

        total = self._session.execute(
            select(func.count()).select_from(DeviceModel).where(*filters)
        ).scalar_one()
        rows = (
            self._session.execute(
                select(DeviceModel)
                .where(*filters)
                .order_by(DeviceModel.branch_id.asc(), DeviceModel.id.asc())
                .offset(offset)
                .limit(limit)
            )
            .scalars()
            .all()
        )
        names = self._branch_names(row.branch_id for row in rows)
        return [
            _to_entity(row, self._secrets, names.get(row.branch_id)) for row in rows
        ], int(total)

    def summary(self) -> tuple[int, int, int]:
        rows = self._session.execute(
            select(DeviceModel.status, func.count()).group_by(DeviceModel.status)
        ).all()
        counts = {str(status): int(count) for status, count in rows}
        total = sum(counts.values())
        return total, counts.get(ACTIVE, 0), counts.get(UNREACHABLE, 0)

    # ------------------------------------------------------------ helpers ---
    def _branch_names(self, branch_ids: Iterable[int]) -> dict[int, str]:
        """Read-only lookup of `branches.name` for the devices' branch ids.

        The name is displayed in the registry (`nas.shortname` uses it too), so
        it is resolved here instead of being duplicated on every device row.
        """
        ids = {int(branch_id) for branch_id in branch_ids if branch_id is not None}
        if not ids:
            return {}
        rows = self._session.execute(
            select(BranchModel.id, BranchModel.name).where(BranchModel.id.in_(ids))
        ).all()
        return {int(branch_id): str(name) for branch_id, name in rows}


def _to_entity(
    model: DeviceModel, secret_box: SecretBox, branch_name: str | None = None
) -> Device:
    return Device(
        id=model.id,
        public_id=model.public_id,
        branch_id=model.branch_id,
        host_ip=model.host_ip,
        username=model.username,
        password=secret_box.decrypt(model.password_encrypted),
        api_port=model.api_port,
        protocol=model.protocol,
        os_version=model.os_version,
        capacity=model.capacity,
        nas_secret=model.nas_secret,
        status=model.status,
        radius_status=model.radius_status,
        discovered_hotspot_subnets=list(model.discovered_hotspot_subnets or []),
        latency_ms=model.latency_ms,
        last_check=model.last_check,
        discovered_lan_ips=list(model.discovered_lan_ips or []),
        discovered_hotspot_addresses=list(model.discovered_hotspot_addresses or []),
        discovered_services=list(model.discovered_services or []),
        branch_name=branch_name,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


__all__ = ["SqlAlchemyDeviceRepository"]
