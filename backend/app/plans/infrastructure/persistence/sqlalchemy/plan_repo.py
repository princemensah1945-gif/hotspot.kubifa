"""SQLAlchemy implementation of `PlanRepository`."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.plans.domain.entities.plan import BillingCycle, Plan
from app.plans.domain.exceptions import PlanInUse, PlanNotFound
from app.plans.infrastructure.persistence.sqlalchemy.models import PlanModel


class SqlAlchemyPlanRepository:
    """Adapter: maps between the Plan entity and `plans` rows."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # ----------------------------------------------------------- mutations --
    def add(self, plan: Plan) -> Plan:
        model = PlanModel(
            branch_id=plan.branch_id,
            name=plan.name,
            price_minor=plan.price_minor,
            currency=plan.currency,
            billing_cycle=plan.billing_cycle.value,
            duration=plan.duration,
            expiry_days=plan.expiry_days,
            upload_speed_mbps=plan.upload_speed_mbps,
            download_speed_mbps=plan.download_speed_mbps,
            max_devices=plan.max_devices,
            plan_type=plan.plan_type.value,
            after_trial_policy=plan.after_trial_policy.value,
            trial_daily_cap=plan.trial_daily_cap,
            trial_cooldown_hours=plan.trial_cooldown_hours,
            idle_timeout_minutes=plan.idle_timeout_minutes,
            data_limit_gb=plan.data_limit_gb,
            burst_enabled=plan.burst_enabled,
            burst_multiplier=plan.burst_multiplier,
            burst_upload_mbps=plan.burst_upload_mbps,
            burst_download_mbps=plan.burst_download_mbps,
            burst_threshold_upload_mbps=plan.burst_threshold_upload_mbps,
            burst_threshold_download_mbps=plan.burst_threshold_download_mbps,
            burst_time_seconds=plan.burst_time_seconds,
            fup_enabled=plan.fup_enabled,
            fup_trigger_gb=plan.fup_trigger_gb,
            fup_reduced_upload_mbps=plan.fup_reduced_upload_mbps,
            fup_reduced_download_mbps=plan.fup_reduced_download_mbps,
            is_active=plan.is_active,
        )
        self._session.add(model)
        self._session.flush()
        return _to_entity(model)

    def update(self, plan: Plan) -> Plan:
        if plan.id is None:
            raise PlanNotFound()
        model = self._session.get(PlanModel, plan.id)
        if model is None:
            raise PlanNotFound()

        model.branch_id = plan.branch_id
        model.name = plan.name
        model.price_minor = plan.price_minor
        model.currency = plan.currency
        model.billing_cycle = plan.billing_cycle.value
        model.duration = plan.duration
        model.expiry_days = plan.expiry_days
        model.upload_speed_mbps = plan.upload_speed_mbps
        model.download_speed_mbps = plan.download_speed_mbps
        model.max_devices = plan.max_devices
        model.plan_type = plan.plan_type.value
        model.after_trial_policy = plan.after_trial_policy.value
        model.trial_daily_cap = plan.trial_daily_cap
        model.trial_cooldown_hours = plan.trial_cooldown_hours
        model.idle_timeout_minutes = plan.idle_timeout_minutes
        model.data_limit_gb = plan.data_limit_gb
        model.burst_enabled = plan.burst_enabled
        model.burst_multiplier = plan.burst_multiplier
        model.burst_upload_mbps = plan.burst_upload_mbps
        model.burst_download_mbps = plan.burst_download_mbps
        model.burst_threshold_upload_mbps = plan.burst_threshold_upload_mbps
        model.burst_threshold_download_mbps = plan.burst_threshold_download_mbps
        model.burst_time_seconds = plan.burst_time_seconds
        model.fup_enabled = plan.fup_enabled
        model.fup_trigger_gb = plan.fup_trigger_gb
        model.fup_reduced_upload_mbps = plan.fup_reduced_upload_mbps
        model.fup_reduced_download_mbps = plan.fup_reduced_download_mbps
        model.is_active = plan.is_active
        self._session.flush()
        return _to_entity(model)

    def delete(self, plan_id: int) -> None:
        model = self._session.get(PlanModel, plan_id)
        if model is None:
            raise PlanNotFound()
        self._session.delete(model)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise PlanInUse() from exc

    # ------------------------------------------------------------- queries --
    def get(self, plan_id: int) -> Plan | None:
        model = self._session.get(PlanModel, plan_id)
        return _to_entity(model) if model is not None else None

    def list(
        self,
        *,
        active_only: bool,
        branch_id: int | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Plan], int]:
        filters = []
        if active_only:
            filters.append(PlanModel.is_active.is_(True))
        if branch_id is not None:
            filters.append(PlanModel.branch_id == branch_id)
        total = self._session.execute(
            select(func.count()).select_from(PlanModel).where(*filters)
        ).scalar_one()
        rows = (
            self._session.execute(
                select(PlanModel)
                .where(*filters)
                .order_by(PlanModel.id.desc())
                .offset(offset)
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows], int(total)

    def summary(self) -> tuple[int, int]:
        rows = self._session.execute(
            select(PlanModel.is_active, func.count()).group_by(PlanModel.is_active)
        ).all()
        total = sum(int(count) for _, count in rows)
        active = sum(int(count) for is_active, count in rows if bool(is_active))
        return total, active


def _optional_float(value: object) -> float | None:
    return float(value) if value is not None else None


def _to_entity(model: PlanModel) -> Plan:
    return Plan(
        id=model.id,
        branch_id=model.branch_id,
        name=model.name,
        price_minor=model.price_minor,
        currency=model.currency,
        billing_cycle=BillingCycle(model.billing_cycle),
        duration=model.duration,
        expiry_days=int(model.expiry_days or 30),
        upload_speed_mbps=float(model.upload_speed_mbps),
        download_speed_mbps=float(model.download_speed_mbps),
        max_devices=model.max_devices,
        plan_type=model.plan_type or "PAID",
        after_trial_policy=model.after_trial_policy or "CUT_OFF",
        trial_daily_cap=int(model.trial_daily_cap or 50),
        trial_cooldown_hours=int(model.trial_cooldown_hours or 24),
        idle_timeout_minutes=model.idle_timeout_minutes,
        data_limit_gb=_optional_float(model.data_limit_gb),
        burst_enabled=bool(model.burst_enabled),
        burst_multiplier=model.burst_multiplier,
        burst_upload_mbps=_optional_float(model.burst_upload_mbps),
        burst_download_mbps=_optional_float(model.burst_download_mbps),
        burst_threshold_upload_mbps=_optional_float(
            model.burst_threshold_upload_mbps
        ),
        burst_threshold_download_mbps=_optional_float(
            model.burst_threshold_download_mbps
        ),
        burst_time_seconds=model.burst_time_seconds,
        fup_enabled=bool(model.fup_enabled),
        fup_trigger_gb=model.fup_trigger_gb,
        fup_reduced_upload_mbps=_optional_float(model.fup_reduced_upload_mbps),
        fup_reduced_download_mbps=_optional_float(
            model.fup_reduced_download_mbps
        ),
        is_active=model.is_active,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )
