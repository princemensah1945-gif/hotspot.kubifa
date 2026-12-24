"""SQLAlchemy implementation of the dashboard aggregation port.

The queries join the existing context tables read-only: `transactions`,
`plans`, `branches`, `devices`, `vouchers` and `alerts`.

Status sourcing is deliberately split so every screen agrees with its owner:

* **Device status** comes from the centralized `devices` row.
* **RADIUS status** comes from the RADIUS Registry (`radius_configs.status`),
  the same value the RADIUS page shows - never from the per-device `nas`
  mirror (`devices.radius_status`), which only says whether the router's NAS
  row exists.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import case, distinct, func, or_, select
from sqlalchemy.orm import Session

from app.alerts.infrastructure.persistence.sqlalchemy.models import AlertModel
from app.branches.infrastructure.persistence.sqlalchemy.models import BranchModel
from app.dashboard.domain.repositories.dashboard_repository import (
    BranchQuickViewRow,
    RecentTransactionRow,
    RevenueTrendRow,
)
from app.devices.infrastructure.persistence.sqlalchemy.models import DeviceModel
from app.finance.infrastructure.persistence.sqlalchemy.models import TransactionModel
from app.plans.infrastructure.persistence.sqlalchemy.models import PlanModel
from app.radius.infrastructure.persistence.sqlalchemy.models import RadiusConfigModel
from app.vouchers.domain.entities.voucher import VoucherStatus
from app.vouchers.infrastructure.persistence.sqlalchemy.models import (
    TrialClaimModel,
    VoucherModel,
    VoucherTransactionModel,
)

_SUCCESS = "SUCCESS"
_ACTIVE = "ACTIVE"
_RADIUS_UNKNOWN = "UNKNOWN"


class SqlAlchemyDashboardRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # --------------------------------------------------------------- summary --
    def revenue_today(self, *, start: datetime, end: datetime) -> int:
        """Money for the Revenue Today card: payments + MANUAL vouchers.

        Delegates to `revenue_by_branch`, so the KPI always equals the sum of
        the Branch Quick View rows plus the unattributed remainder.
        """
        by_branch, unattributed = self.revenue_by_branch(start=start, end=end)
        return sum(by_branch.values()) + unattributed

    def revenue_by_branch(
        self, *, start: datetime, end: datetime
    ) -> tuple[dict[int, int], int]:
        """Revenue per branch in the window plus the unattributed remainder.

        Two sources, the same rule the Finance ledger uses:

        * **Payments** - `transactions` with `status='SUCCESS'`, attributed to
          a branch through `plans.branch_id`.
        * **Voucher sales** - `voucher_transactions` with
          `result='SUCCESS' AND channel='MANUAL'` (codes typed into the
          portal). Online purchases are already in `transactions` and are
          never added a second time.

        Money that cannot be tied to a branch (`transactions.plan_id IS NULL`,
        a plan without a branch, or a voucher row with `branch_id IS NULL`) is
        returned as the second tuple item, so callers can reconcile exactly.
        """
        payments, payments_unattributed = self._payment_revenue_by_branch(
            start=start, end=end
        )
        vouchers, vouchers_unattributed = self._voucher_revenue_by_branch(
            start=start, end=end
        )
        combined = dict(payments)
        for branch_id, amount in vouchers.items():
            combined[branch_id] = combined.get(branch_id, 0) + amount
        return combined, payments_unattributed + vouchers_unattributed

    def _payment_revenue_by_branch(
        self, *, start: datetime, end: datetime
    ) -> tuple[dict[int, int], int]:
        events = self._payment_events(start=start, end=end).subquery()
        rows = self._session.execute(
            select(
                BranchModel.id.label("branch_id"),
                func.coalesce(
                    func.sum(events.c.amount_minor), 0
                ).label("amount_minor"),
            )
            .select_from(
                events.outerjoin(PlanModel, PlanModel.id == events.c.plan_id)
                .outerjoin(BranchModel, BranchModel.id == PlanModel.branch_id)
            )
            .group_by(BranchModel.id)
        ).all()
        return _split_by_branch(rows)

    def _voucher_revenue_by_branch(
        self, *, start: datetime, end: datetime
    ) -> tuple[dict[int, int], int]:
        events = self._voucher_events(start=start, end=end).subquery()
        rows = self._session.execute(
            select(
                BranchModel.id.label("branch_id"),
                func.coalesce(
                    func.sum(events.c.amount_minor), 0
                ).label("amount_minor"),
            )
            .select_from(
                events.outerjoin(
                    BranchModel, BranchModel.id == events.c.branch_id
                )
            )
            .group_by(BranchModel.id)
        ).all()
        return _split_by_branch(rows)

    def _payment_events(self, *, start: datetime, end: datetime):
        """SUCCESS payments in the window - the shared revenue source."""
        occurred = _occurred_at()
        return select(
            occurred.label("occurred_at"),
            TransactionModel.amount_minor.label("amount_minor"),
            TransactionModel.plan_id.label("plan_id"),
        ).where(
            TransactionModel.status == _SUCCESS,
            # GHS 0 rows (free-trial charges) are never revenue.
            TransactionModel.amount_minor > 0,
            occurred >= start,
            occurred < end,
        )

    def _voucher_events(self, *, start: datetime, end: datetime):
        """SUCCESS MANUAL voucher sales in the window - shared revenue source."""
        return select(
            VoucherTransactionModel.occurred_at.label("occurred_at"),
            VoucherTransactionModel.amount_minor.label("amount_minor"),
            VoucherTransactionModel.branch_id.label("branch_id"),
        ).where(
            VoucherTransactionModel.result == _SUCCESS,
            VoucherTransactionModel.channel == "MANUAL",
            # A typed-in free-trial code is GHS 0: activity, not revenue.
            VoucherTransactionModel.amount_minor > 0,
            VoucherTransactionModel.occurred_at >= start,
            VoucherTransactionModel.occurred_at < end,
        )

    def new_users_today(self, *, start: datetime, end: datetime) -> int:
        statement = select(
            func.count(distinct(VoucherModel.mac_address))
        ).where(
            VoucherModel.status.in_(
                [VoucherStatus.USED, VoucherStatus.IN_USE]
            ),
            VoucherModel.mac_address.is_not(None),
            VoucherModel.used_at.is_not(None),
            VoucherModel.used_at >= start,
            VoucherModel.used_at < end,
        )
        return int(self._session.execute(statement).scalar_one())

    def device_counts(self) -> tuple[int, int]:
        rows = self._session.execute(
            select(DeviceModel.status, func.count()).group_by(DeviceModel.status)
        ).all()
        counts = {str(status): int(count) for status, count in rows}
        return counts.get(_ACTIVE, 0), sum(counts.values())

    def max_capacity(self) -> int:
        statement = select(func.coalesce(func.sum(DeviceModel.capacity), 0))
        return int(self._session.execute(statement).scalar_one())

    def free_trial_stats(
        self, *, start: datetime, end: datetime
    ) -> tuple[int, int]:
        """Daily free-trial cap and today's claims, bucketed like enforcement.

        Enforcement counts claims per ``(plan_id, branch_id)`` inside the local
        calendar day (`local_day_window(APP_TIMEZONE)`), so the card sums those
        same buckets over the active FREE_TRIAL plans instead of counting every
        claim row globally: `cap` is the sum of `trial_daily_cap`, `claims` is
        today's claims in those buckets.
        """
        plans = self._session.execute(
            select(
                PlanModel.id,
                PlanModel.branch_id,
                PlanModel.trial_daily_cap,
            ).where(
                PlanModel.plan_type == "FREE_TRIAL",
                PlanModel.is_active.is_(True),
            )
        ).all()
        if not plans:
            return 0, 0
        rows = self._session.execute(
            select(
                TrialClaimModel.plan_id,
                TrialClaimModel.branch_id,
                func.count(),
            )
            .where(
                TrialClaimModel.plan_id.in_([int(plan.id) for plan in plans]),
                TrialClaimModel.claimed_at >= start,
                TrialClaimModel.claimed_at < end,
            )
            .group_by(TrialClaimModel.plan_id, TrialClaimModel.branch_id)
        ).all()
        claims_by_bucket = {
            (int(plan_id), int(branch_id)): int(count)
            for plan_id, branch_id, count in rows
        }
        cap = 0
        claims = 0
        for plan in plans:
            cap += int(plan.trial_daily_cap or 0)
            claims += claims_by_bucket.get((int(plan.id), int(plan.branch_id)), 0)
        return cap, claims

    def active_alert_counts(self) -> tuple[int, int]:
        rows = self._session.execute(
            select(AlertModel.severity, func.count())
            .where(AlertModel.status == _ACTIVE)
            .group_by(AlertModel.severity)
        ).all()
        counts = {str(severity): int(count) for severity, count in rows}
        return counts.get("CRITICAL", 0), counts.get("WARNING", 0)

    # ---------------------------------------------------------------- trends --
    def revenue_trend(
        self, *, start: datetime, end: datetime, tz_offset: str
    ) -> list[RevenueTrendRow]:
        """Money per local day - MoMo payments plus MANUAL voucher sales.

        Reuses the two revenue sources (`_payment_events`, `_voucher_events`),
        so the chart, the Revenue Today card and the Branch Quick View follow
        one rule: paid transactions + MANUAL redemptions, no duplicate online
        voucher payments and no GHS 0 free trials.
        """
        payment_events = self._payment_events(start=start, end=end).subquery()
        voucher_events = self._voucher_events(start=start, end=end).subquery()

        payment_day = func.date(
            func.convert_tz(payment_events.c.occurred_at, "+00:00", tz_offset)
        )
        payments = select(
            payment_day.label("day"),
            payment_events.c.amount_minor.label("amount_minor"),
        )

        voucher_day = func.date(
            func.convert_tz(voucher_events.c.occurred_at, "+00:00", tz_offset)
        )
        redemptions = select(
            voucher_day.label("day"),
            voucher_events.c.amount_minor.label("amount_minor"),
        )

        combined = payments.union_all(redemptions).subquery()
        statement = (
            select(
                combined.c.day.label("day"),
                func.coalesce(
                    func.sum(combined.c.amount_minor), 0
                ).label("amount_minor"),
                func.count().label("transactions"),
            )
            .group_by(combined.c.day)
            .order_by(combined.c.day)
        )
        rows = self._session.execute(statement).all()
        return [
            RevenueTrendRow(
                day=_as_date(row.day),
                amount_minor=int(row.amount_minor or 0),
                transactions=int(row.transactions),
            )
            for row in rows
        ]

    # ------------------------------------------------------------ tables ------
    def recent_transactions(self, *, limit: int) -> list[RecentTransactionRow]:
        occurred = _occurred_at()
        source = case(
            (TransactionModel.express_pay_ref.is_not(None), "ExpressPay"),
            else_="MOMO",
        )
        statement = (
            select(
                TransactionModel.id,
                occurred.label("occurred_at"),
                TransactionModel.mac_address,
                TransactionModel.phone,
                TransactionModel.amount_minor,
                source.label("source"),
                PlanModel.name.label("plan_name"),
                BranchModel.name.label("branch_name"),
            )
            .select_from(TransactionModel)
            .outerjoin(PlanModel, PlanModel.id == TransactionModel.plan_id)
            .outerjoin(BranchModel, BranchModel.id == PlanModel.branch_id)
            .where(TransactionModel.status == _SUCCESS)
            .order_by(occurred.desc(), TransactionModel.id.desc())
            .limit(max(1, limit))
        )
        rows = self._session.execute(statement).all()
        return [
            RecentTransactionRow(
                id=int(row.id),
                occurred_at=row.occurred_at,
                mac_address=row.mac_address,
                phone=row.phone,
                plan_name=row.plan_name,
                branch_name=row.branch_name,
                source=str(row.source),
                amount_minor=int(row.amount_minor),
            )
            for row in rows
        ]

    def recent_voucher_sales(self, *, limit: int) -> list[RecentTransactionRow]:
        """Successful voucher activity not already represented by a payment.

        MANUAL redemptions are always included. ONLINE rows are included only
        when they are not the fulfillment of a successful ExpressPay
        transaction (for example free-trial claims with `TRIAL-...` refs), so
        paid online purchases are not duplicated as MOMO + VOUCHER rows.
        """
        paid_refs = select(TransactionModel.express_pay_ref).where(
            TransactionModel.status == _SUCCESS,
            TransactionModel.express_pay_ref.is_not(None),
        )
        statement = (
            select(
                VoucherTransactionModel.id,
                VoucherTransactionModel.occurred_at,
                VoucherTransactionModel.mac_address,
                VoucherTransactionModel.plan_name,
                BranchModel.name.label("branch_name"),
                VoucherTransactionModel.amount_minor,
            )
            .select_from(VoucherTransactionModel)
            .outerjoin(
                BranchModel, BranchModel.id == VoucherTransactionModel.branch_id
            )
            .where(
                VoucherTransactionModel.result == _SUCCESS,
                or_(
                    VoucherTransactionModel.channel == "MANUAL",
                    VoucherTransactionModel.payment_ref.is_(None),
                    ~VoucherTransactionModel.payment_ref.in_(paid_refs),
                ),
            )
            .order_by(
                VoucherTransactionModel.occurred_at.desc(),
                VoucherTransactionModel.id.desc(),
            )
            .limit(max(1, limit))
        )
        rows = self._session.execute(statement).all()
        return [
            RecentTransactionRow(
                id=int(row.id),
                occurred_at=row.occurred_at,
                mac_address=row.mac_address,
                phone=None,
                plan_name=row.plan_name,
                branch_name=row.branch_name,
                source="Voucher",
                amount_minor=int(row.amount_minor or 0),
            )
            for row in rows
        ]

    def branch_quick_view(
        self, *, start: datetime, end: datetime, limit: int
    ) -> list[BranchQuickViewRow]:
        revenue_by_branch = self.revenue_by_branch(start=start, end=end)[0]
        alerts_subquery = (
            select(
                AlertModel.branch_id.label("branch_id"),
                func.count().label("alerts_count"),
            )
            .select_from(AlertModel)
            .where(
                AlertModel.status == _ACTIVE,
                AlertModel.branch_id.is_not(None),
            )
            .group_by(AlertModel.branch_id)
            .subquery()
        )
        first_device = (
            select(
                DeviceModel.branch_id.label("branch_id"),
                func.min(DeviceModel.id).label("device_id"),
            )
            .group_by(DeviceModel.branch_id)
            .subquery()
        )
        # RADIUS health is owned by the Registry: the default configuration
        # wins, otherwise the oldest one. This is the exact value rendered on
        # the RADIUS page, so the two screens can never disagree.
        radius_status_scalar = (
            select(RadiusConfigModel.status)
            .order_by(
                RadiusConfigModel.is_default.desc(),
                RadiusConfigModel.id.asc(),
            )
            .limit(1)
            .scalar_subquery()
        )
        device_subquery = (
            select(
                DeviceModel.branch_id.label("branch_id"),
                DeviceModel.host_ip.label("host_ip"),
                DeviceModel.status.label("status"),
            )
            .join(first_device, DeviceModel.id == first_device.c.device_id)
            .subquery()
        )

        statement = (
            select(
                BranchModel.id.label("branch_id"),
                BranchModel.name.label("branch_name"),
                func.coalesce(
                    device_subquery.c.host_ip, BranchModel.device_ip
                ).label("device_ip"),
                func.coalesce(
                    device_subquery.c.status, BranchModel.device_status
                ).label("device_status"),
                func.coalesce(
                    radius_status_scalar, _RADIUS_UNKNOWN
                ).label("radius_status"),
                func.coalesce(
                    alerts_subquery.c.alerts_count, 0
                ).label("alerts_count"),
            )
            .select_from(BranchModel)
            .outerjoin(
                alerts_subquery, alerts_subquery.c.branch_id == BranchModel.id
            )
            .outerjoin(
                device_subquery, device_subquery.c.branch_id == BranchModel.id
            )
            .order_by(BranchModel.name.asc())
        )
        rows = self._session.execute(statement).all()
        items: list[BranchQuickViewRow] = []
        for row in rows:
            device_status = str(row.device_status or "UNKNOWN")
            # Registry status: identical to the RADIUS page, for every branch.
            radius_status = str(row.radius_status or _RADIUS_UNKNOWN)
            items.append(
                BranchQuickViewRow(
                    branch_id=int(row.branch_id),
                    branch_name=str(row.branch_name),
                    device_ip=row.device_ip,
                    device_status=device_status,
                    radius_status=radius_status,
                    revenue_minor=revenue_by_branch.get(int(row.branch_id), 0),
                    alerts_count=int(row.alerts_count or 0),
                )
            )
        # Highest revenue first, name as the tie breaker (rows are few).
        items.sort(key=lambda item: (-item.revenue_minor, item.branch_name))
        return items[: max(1, limit)]


def _occurred_at():
    return func.coalesce(TransactionModel.paid_at, TransactionModel.created_at)


def _split_by_branch(rows) -> tuple[dict[int, int], int]:
    """Fold `(branch_id, amount_minor)` rows into per-branch totals.

    Rows without a branch id (`None`) accumulate into the unattributed total
    instead of being dropped, so `sum(per-branch) + unattributed` always equals
    the revenue of the window.
    """
    by_branch: dict[int, int] = {}
    unattributed = 0
    for row in rows:
        amount = int(row.amount_minor or 0)
        if amount == 0:
            continue
        if row.branch_id is None:
            # No plan / plan without a branch / voucher of a deleted branch.
            unattributed += amount
            continue
        branch_id = int(row.branch_id)
        by_branch[branch_id] = by_branch.get(branch_id, 0) + amount
    return by_branch, unattributed


def _as_date(value: object) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])
