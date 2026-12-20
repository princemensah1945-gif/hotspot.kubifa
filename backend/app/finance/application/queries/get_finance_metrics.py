"""GetFinanceMetrics query: period cards plus the fixed week/month windows.

Money rule:
  * MoMo (ExpressPay) revenue = SUCCESS transactions in the window;
  * voucher revenue = SUCCESS MANUAL redemptions in the window;
  * failed rows are counted and displayed but never added to revenue;
  * ONLINE voucher redemptions are excluded from the voucher number because
    they are the fulfilment of a payment already counted as MoMo.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, datetime

from app.finance.application.dto import FinanceMetricsDTO, minor_to_ghs
from app.finance.application.windows import FinanceWindow, finance_windows
from app.finance.domain.repositories.transaction_repository import (
    TransactionRepository,
)
from app.shared.clock import utcnow

#: `(start, end) -> totals` for one window; supplied by the composition layer.
WindowTotals = Callable[[datetime, datetime], Mapping[str, int]]


class GetFinanceMetricsHandler:
    def __init__(
        self,
        repository: TransactionRepository,
        *,
        timezone: str,
        voucher_sales: WindowTotals | None = None,
    ) -> None:
        self._repository = repository
        self._timezone = timezone
        self._voucher_sales = voucher_sales or (lambda _start, _end: {})

    def handle(
        self,
        *,
        period: str = "today",
        start_date: date | None = None,
        end_date: date | None = None,
        now: datetime | None = None,
    ) -> FinanceMetricsDTO:
        current = now or utcnow()
        period_window, week_window, month_window = finance_windows(
            self._timezone,
            period=period,
            start_date=start_date,
            end_date=end_date,
            now=current,
        )
        selected = self._totals(period_window)
        week = self._totals(week_window)
        month = self._totals(month_window)

        today_window, _, _ = finance_windows(
            self._timezone, period="today", now=current
        )
        today = self._totals(today_window)

        month_sales = month["momo_count"] + month["voucher_count"]
        month_minor = month["momo_minor"] + month["voucher_minor"]
        average_minor = int(month_minor / month_sales) if month_sales else 0

        return FinanceMetricsDTO(
            period=period,
            period_start=period_window.start.isoformat(),
            period_end=period_window.end.isoformat(),
            revenue_period_ghs=minor_to_ghs(
                selected["momo_minor"] + selected["voucher_minor"]
            ),
            revenue_period_momo_ghs=minor_to_ghs(selected["momo_minor"]),
            revenue_period_voucher_ghs=minor_to_ghs(selected["voucher_minor"]),
            revenue_week_ghs=minor_to_ghs(week["momo_minor"] + week["voucher_minor"]),
            revenue_week_momo_ghs=minor_to_ghs(week["momo_minor"]),
            revenue_week_voucher_ghs=minor_to_ghs(week["voucher_minor"]),
            revenue_month_ghs=minor_to_ghs(
                month["momo_minor"] + month["voucher_minor"]
            ),
            revenue_month_momo_ghs=minor_to_ghs(month["momo_minor"]),
            revenue_month_voucher_ghs=minor_to_ghs(month["voucher_minor"]),
            failed_count=selected["failed_count"],
            failed_amount_ghs=minor_to_ghs(selected["failed_minor"]),
            transactions_period=selected["attempts"],
            revenue_today_ghs=minor_to_ghs(today["momo_minor"]),
            revenue_today_voucher_ghs=minor_to_ghs(today["voucher_minor"]),
            transactions_today=today["attempts"],
            average_order_value_ghs=minor_to_ghs(average_minor),
        )

    def _totals(self, window: FinanceWindow) -> dict[str, int]:
        money = self._repository.window_aggregates(
            start=window.start, end=window.end
        )
        vouchers = self._voucher_sales(window.start, window.end)

        momo_minor = int(money.get("success_minor", 0))
        voucher_minor = int(vouchers.get("revenue_minor", 0))
        momo_count = int(money.get("success_count", 0))
        voucher_count = int(vouchers.get("success_count", 0))
        failed_count = int(money.get("failed_count", 0)) + int(
            vouchers.get("failed_count", 0)
        )
        failed_minor = int(money.get("failed_minor", 0)) + int(
            vouchers.get("failed_amount_minor", 0)
        )
        voucher_attempts = (
            voucher_count
            + int(vouchers.get("failed_count", 0))
            + int(vouchers.get("already_active_count", 0))
        )

        return {
            "momo_minor": momo_minor,
            "voucher_minor": voucher_minor,
            "momo_count": momo_count,
            "voucher_count": voucher_count,
            "failed_count": failed_count,
            "failed_minor": failed_minor,
            "attempts": int(money.get("all_count", 0)) + voucher_attempts,
        }

