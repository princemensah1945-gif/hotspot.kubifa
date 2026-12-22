"""SQLAlchemy implementation of `InfrastructureDeviceRepository`."""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.branches.infrastructure.persistence.sqlalchemy.models import BranchModel
from app.devices.domain.entities.infrastructure_device import InfrastructureDevice
from app.devices.domain.exceptions import (
    InfrastructureDeviceNotFound,
    StaticIpAlreadyAssigned,
)
from app.devices.infrastructure.persistence.sqlalchemy.models import (
    InfrastructureDeviceModel,
)


class SqlAlchemyInfrastructureDeviceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ----------------------------------------------------------- mutations --
    def add(self, device: InfrastructureDevice) -> InfrastructureDevice:
        row = InfrastructureDeviceModel(
            public_id=device.public_id,
            branch_id=device.branch_id,
            parent_router_id=device.parent_router_id,
            parent_infra_device_id=device.parent_infra_device_id,
            name=device.name,
            device_type=device.device_type,
            static_ip=device.static_ip,
            status=device.status,
            latency_ms=device.latency_ms,
            last_check=device.last_check,
        )
        self._session.add(row)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise StaticIpAlreadyAssigned(
                "That static IP was just assigned to another infrastructure "
                "device. Refresh the available IP list and choose another."
            ) from exc
        return _to_entity(
            row,
            self._branch_names([row.branch_id]).get(row.branch_id),
        )

    def update(self, device: InfrastructureDevice) -> InfrastructureDevice:
        if device.id is None:
            raise InfrastructureDeviceNotFound()
        row = self._session.get(InfrastructureDeviceModel, device.id)
        if row is None:
            raise InfrastructureDeviceNotFound()

        row.name = device.name
        row.device_type = device.device_type
        row.static_ip = device.static_ip
        row.parent_router_id = device.parent_router_id
        row.parent_infra_device_id = device.parent_infra_device_id
        row.status = device.status
        row.latency_ms = device.latency_ms
        row.last_check = device.last_check
        self._session.flush()
        return _to_entity(
            row,
            self._branch_names([row.branch_id]).get(row.branch_id),
        )

    def delete(self, device_id: int) -> None:
        row = self._session.get(InfrastructureDeviceModel, device_id)
        if row is None:
            raise InfrastructureDeviceNotFound()
        self._session.delete(row)
        self._session.flush()

    # ------------------------------------------------------------- queries --
    def get(self, device_id: int) -> InfrastructureDevice | None:
        row = self._session.get(InfrastructureDeviceModel, device_id)
        if row is None:
            return None
        return _to_entity(
            row, self._branch_names([row.branch_id]).get(row.branch_id)
        )

    def find_by_static_ip(
        self, branch_id: int, static_ip: str
    ) -> InfrastructureDevice | None:
        row = (
            self._session.execute(
                select(InfrastructureDeviceModel).where(
                    InfrastructureDeviceModel.branch_id == branch_id,
                    InfrastructureDeviceModel.static_ip == static_ip.strip(),
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            return None
        return _to_entity(
            row, self._branch_names([row.branch_id]).get(row.branch_id)
        )

    def list(self, *, branch_id: int | None = None) -> list[InfrastructureDevice]:
        filters = []
        if branch_id is not None:
            filters.append(InfrastructureDeviceModel.branch_id == branch_id)
        rows = (
            self._session.execute(
                select(InfrastructureDeviceModel)
                .where(*filters)
                .order_by(
                    InfrastructureDeviceModel.branch_id.asc(),
                    InfrastructureDeviceModel.id.asc(),
                )
            )
            .scalars()
            .all()
        )
        names = self._branch_names(row.branch_id for row in rows)
        return [_to_entity(row, names.get(row.branch_id)) for row in rows]

    # ------------------------------------------------------------- helpers --
    def _branch_names(self, branch_ids: Iterable[int]) -> dict[int, str]:
        ids = {int(branch_id) for branch_id in branch_ids if branch_id is not None}
        if not ids:
            return {}
        rows = self._session.execute(
            select(BranchModel.id, BranchModel.name).where(BranchModel.id.in_(ids))
        ).all()
        return {int(branch_id): str(name) for branch_id, name in rows}


def _to_entity(
    row: InfrastructureDeviceModel,
    branch_name: str | None = None,
) -> InfrastructureDevice:
    return InfrastructureDevice(
        id=row.id,
        public_id=row.public_id,
        branch_id=row.branch_id,
        name=row.name,
        device_type=row.device_type,
        static_ip=row.static_ip,
        parent_router_id=row.parent_router_id,
        parent_infra_device_id=row.parent_infra_device_id,
        status=row.status,
        latency_ms=row.latency_ms,
        last_check=row.last_check,
        branch_name=branch_name,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
