"""SQLAlchemy implementation of `BranchRepository`.

The `device_ip` / `max_clients` / `device_status` columns on `branches` are a
cache. The authoritative source is the device registered for that branch, so
every read projects the linked device over the stored values (the lowest device
id wins when a branch has several routers).
"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.branches.domain.entities.branch import Branch
from app.branches.domain.exceptions import (
    BranchAlreadyExists,
    BranchInUse,
    BranchNotFound,
)
from app.branches.infrastructure.persistence.sqlalchemy.models import BranchModel
from app.devices.infrastructure.persistence.sqlalchemy.models import DeviceModel

# Device status -> branch status. UNREACHABLE is a real device state, so it is
# surfaced as-is instead of being flattened to UNKNOWN.
_DEVICE_STATUS_MAP: dict[str, str] = {
    "ACTIVE": "ACTIVE",
    "INACTIVE": "INACTIVE",
    "UNREACHABLE": "UNREACHABLE",
}


class SqlAlchemyBranchRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ----------------------------------------------------------- mutations --
    def add(self, branch: Branch) -> Branch:
        model = BranchModel(
            name=branch.name,
            location=branch.location,
            timezone=branch.timezone,
            device_ip=branch.device_ip,
            max_clients=branch.max_clients,
            device_status=branch.device_status,
            is_active=branch.is_active,
        )
        self._session.add(model)
        try:
            self._session.flush()
        except IntegrityError as exc:
            # uq_branches_name - names are unique (case-insensitive in MySQL).
            self._session.rollback()
            raise BranchAlreadyExists() from exc
        return _to_entity(model)

    def update(self, branch: Branch) -> Branch:
        if branch.id is None:
            raise BranchNotFound()
        model = self._session.get(BranchModel, branch.id)
        if model is None:
            raise BranchNotFound()

        model.name = branch.name
        model.location = branch.location
        model.timezone = branch.timezone
        model.device_ip = branch.device_ip
        model.max_clients = branch.max_clients
        model.device_status = branch.device_status
        model.is_active = branch.is_active
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise BranchAlreadyExists() from exc
        return self._with_device(model)

    def delete(self, branch_id: int) -> None:
        model = self._session.get(BranchModel, branch_id)
        if model is None:
            raise BranchNotFound()
        self._session.delete(model)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise BranchInUse() from exc

    # ------------------------------------------------------------ queries ---
    def get(self, branch_id: int) -> Branch | None:
        model = self._session.get(BranchModel, branch_id)
        if model is None:
            return None
        return self._with_device(model)

    def list(
        self, *, active_only: bool, search: str | None, offset: int, limit: int
    ) -> tuple[list[Branch], int]:
        filters = []
        if active_only:
            filters.append(BranchModel.is_active.is_(True))
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    BranchModel.name.like(pattern),
                    BranchModel.location.like(pattern),
                )
            )

        total = self._session.execute(
            select(func.count()).select_from(BranchModel).where(*filters)
        ).scalar_one()
        rows = (
            self._session.execute(
                select(BranchModel)
                .where(*filters)
                .order_by(BranchModel.name.asc())
                .offset(offset)
                .limit(limit)
            )
            .scalars()
            .all()
        )
        devices = self._devices_for(branch.id for branch in rows)
        return [
            _to_entity(branch, devices.get(branch.id)) for branch in rows
        ], int(total)

    def summary(self) -> tuple[int, int]:
        rows = self._session.execute(
            select(BranchModel.is_active, func.count()).group_by(
                BranchModel.is_active
            )
        ).all()
        total = sum(int(count) for _, count in rows)
        active = sum(int(count) for is_active, count in rows if bool(is_active))
        return total, active

    # ------------------------------------------------------------ helpers ---
    def _with_device(self, model: BranchModel) -> Branch:
        return _to_entity(model, self._devices_for([model.id]).get(model.id))

    def _devices_for(
        self, branch_ids: Iterable[int]
    ) -> dict[int, tuple[str, int | None, str]]:
        """Return `branch_id -> (host_ip, capacity, status)` for the first device."""
        ids = {int(branch_id) for branch_id in branch_ids if branch_id is not None}
        if not ids:
            return {}

        rows = self._session.execute(
            select(
                DeviceModel.branch_id,
                DeviceModel.host_ip,
                DeviceModel.capacity,
                DeviceModel.status,
            )
            .where(DeviceModel.branch_id.in_(ids))
            .order_by(DeviceModel.id.asc())
        ).all()

        devices: dict[int, tuple[str, int | None, str]] = {}
        for branch_id, host_ip, capacity, status in rows:
            # Lowest device id wins; extras are ignored on purpose so a branch
            # always reports one stable router in the registry.
            devices.setdefault(
                int(branch_id),
                (str(host_ip), capacity, _DEVICE_STATUS_MAP.get(str(status), "UNKNOWN")),
            )
        return devices


def _to_entity(
    model: BranchModel,
    device: tuple[str, int | None, str] | None = None,
) -> Branch:
    device_ip, capacity, device_status = device or (None, None, "UNKNOWN")
    return Branch(
        id=model.id,
        name=model.name,
        location=model.location,
        timezone=model.timezone,
        device_ip=device_ip or model.device_ip,
        max_clients=capacity if capacity is not None else model.max_clients,
        device_status=device_status,
        is_active=model.is_active,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )
