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
from app.branches.domain.services.portal_identity import (
    generate_portal_key,
    normalise_branch_slug,
    slugify_branch_name,
)
from app.branches.infrastructure.persistence.sqlalchemy.models import BranchModel
from app.core.config import get_settings
from app.dashboard.domain.value_objects.dashboard_metrics import local_day_window
from app.devices.infrastructure.persistence.sqlalchemy.models import DeviceModel
from app.vouchers.infrastructure.persistence.sqlalchemy.trial_cap_stats import (
    trial_cap_stats,
)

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
        slug = branch.branch_slug or slugify_branch_name(branch.name)
        slug = self._unique_slug(slug)
        portal_key = branch.portal_key or generate_portal_key()
        model = BranchModel(
            name=branch.name,
            location=branch.location,
            branch_slug=slug,
            portal_key=portal_key,
            timezone=branch.timezone,
            subnet=branch.subnet,
            device_ip=branch.device_ip,
            max_clients=branch.max_clients,
            upload_capacity_mbps=branch.upload_capacity_mbps,
            download_capacity_mbps=branch.download_capacity_mbps,
            pcq_download_rate=branch.pcq_download_rate,
            pcq_upload_rate=branch.pcq_upload_rate,
            pcq_total_limit_kib=branch.pcq_total_limit_kib,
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
        if branch.branch_slug:
            model.branch_slug = branch.branch_slug
        if branch.portal_key:
            model.portal_key = branch.portal_key
        model.timezone = branch.timezone
        model.subnet = branch.subnet
        model.device_ip = branch.device_ip
        model.max_clients = branch.max_clients
        model.upload_capacity_mbps = branch.upload_capacity_mbps
        model.download_capacity_mbps = branch.download_capacity_mbps
        model.pcq_download_rate = branch.pcq_download_rate
        model.pcq_upload_rate = branch.pcq_upload_rate
        model.pcq_total_limit_kib = branch.pcq_total_limit_kib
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

    def get_by_portal(
        self, *, branch_slug: str, portal_key: str
    ) -> Branch | None:
        slug = normalise_branch_slug(branch_slug)
        key = str(portal_key or "").strip().lower()
        if not slug or len(key) != 32 or not key.isalnum():
            return None
        model = self._session.execute(
            select(BranchModel).where(
                BranchModel.branch_slug == slug,
                BranchModel.portal_key == key,
            )
        ).scalar_one_or_none()
        if model is None:
            return None
        return self._with_device(model)

    def regenerate_portal_key(self, branch_id: int) -> Branch:
        model = self._session.get(BranchModel, branch_id)
        if model is None:
            raise BranchNotFound()
        model.portal_key = generate_portal_key()
        self._session.flush()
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
        trials = self._trial_stats_for(branch.id for branch in rows)
        return [
            _to_entity(branch, devices.get(branch.id), trials.get(branch.id))
            for branch in rows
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
    def _unique_slug(self, slug: str) -> str:
        base = slugify_branch_name(slug)
        candidate = base
        suffix = 2
        while self._session.execute(
            select(BranchModel.id).where(BranchModel.branch_slug == candidate).limit(1)
        ).scalar_one_or_none() is not None:
            tail = f"-{suffix}"
            candidate = f"{base[: 64 - len(tail)]}{tail}"
            suffix += 1
        return candidate

    def _with_device(self, model: BranchModel) -> Branch:
        return _to_entity(
            model,
            self._devices_for([model.id]).get(model.id),
            self._trial_stats_for([model.id]).get(model.id),
        )

    def _devices_for(
        self, branch_ids: Iterable[int]
    ) -> dict[int, tuple[str, int | None, str, list[str]]]:
        """Return `branch_id -> (host_ip, capacity, status, hotspot_subnets)`."""
        ids = {int(branch_id) for branch_id in branch_ids if branch_id is not None}
        if not ids:
            return {}

        rows = self._session.execute(
            select(
                DeviceModel.branch_id,
                DeviceModel.host_ip,
                DeviceModel.capacity,
                DeviceModel.status,
                DeviceModel.discovered_hotspot_subnets,
            )
            .where(DeviceModel.branch_id.in_(ids))
            .order_by(DeviceModel.id.asc())
        ).all()

        devices: dict[int, tuple[str, int | None, str, list[str]]] = {}
        for branch_id, host_ip, capacity, status, subnets in rows:
            # Lowest device id wins; extras are ignored on purpose so a branch
            # always reports one stable router in the registry.
            devices.setdefault(
                int(branch_id),
                (
                    str(host_ip),
                    capacity,
                    _DEVICE_STATUS_MAP.get(str(status), "UNKNOWN"),
                    _hotspot_subnet_strings(subnets),
                ),
            )
        return devices

    def _trial_stats_for(
        self, branch_ids: Iterable[int]
    ) -> dict[int, tuple[str, int | None, int | None]]:
        """Return `branch_id -> (status, claims_today, daily_cap)` for free trials.

        Uses the same definition as the Dashboard card and the claim endpoint
        (`trial_cap_stats`): ACTIVE FREE_TRIAL plans only, local calendar day,
        claims per (plan, branch) bucket. A disabled trial plan contributes
        neither its cap nor its claims; a branch without any trial plan is
        absent (rendered as unknown).
        """
        ids = {
            int(branch_id) for branch_id in branch_ids if branch_id is not None
        }
        if not ids:
            return {}
        window = local_day_window(get_settings().app_timezone, days=1)
        buckets = trial_cap_stats(
            self._session,
            start=window.start_utc,
            end=window.end_utc,
            branch_ids=ids,
        )
        return {
            branch_id: (
                "ACTIVE" if bucket.active else "INACTIVE",
                bucket.claims,
                bucket.cap,
            )
            for branch_id, bucket in buckets.items()
        }


def _hotspot_subnet_strings(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    subnets: list[str] = []
    for item in raw:
        if isinstance(item, dict):
            subnet = str(item.get("subnet") or "").strip()
        else:
            subnet = str(item or "").strip()
        if subnet and subnet not in subnets:
            subnets.append(subnet)
    return subnets


def _to_entity(
    model: BranchModel,
    device: tuple[str, int | None, str, list[str]] | None = None,
    trial: tuple[str, int | None, int | None] | None = None,
) -> Branch:
    device_ip, capacity, device_status, hotspot_subnets = device or (
        None,
        None,
        "UNKNOWN",
        [],
    )
    trial_status, trial_claims, trial_cap = trial or ("UNKNOWN", None, None)
    return Branch(
        id=model.id,
        name=model.name,
        location=model.location,
        branch_slug=model.branch_slug or slugify_branch_name(model.name),
        portal_key=model.portal_key or generate_portal_key(),
        subnet=model.subnet,
        hotspot_subnets=hotspot_subnets,
        timezone=model.timezone,
        device_ip=device_ip or model.device_ip,
        max_clients=capacity if capacity is not None else model.max_clients,
        upload_capacity_mbps=(
            float(model.upload_capacity_mbps)
            if model.upload_capacity_mbps is not None
            else None
        ),
        download_capacity_mbps=(
            float(model.download_capacity_mbps)
            if model.download_capacity_mbps is not None
            else None
        ),
        pcq_download_rate=float(model.pcq_download_rate or 0),
        pcq_upload_rate=float(model.pcq_upload_rate or 0),
        pcq_total_limit_kib=int(model.pcq_total_limit_kib or 15000),
        device_status=device_status,
        is_active=model.is_active,
        created_at=model.created_at,
        updated_at=model.updated_at,
        free_trial_status=trial_status,
        free_trial_claims=trial_claims,
        free_trial_daily_cap=trial_cap,
    )
