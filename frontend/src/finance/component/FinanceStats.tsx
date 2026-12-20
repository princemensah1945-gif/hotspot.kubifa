/**
 * Finance cards, card-by-card.
 *
 * Period and status now live in the table's three-dot menu; the cards always
 * show the period selected there.
 *   Revenue <period> (Online) = MoMo + manual voucher redemptions
 *   MoMo Today                = successful ExpressPay payments
 *   Voucher Redeemed Today    = successful manual redemptions
 *   Week / Month              = Monday/1st -> now, both channels
 *   Failed <period>           = shown in the ledger, never counted
 */

import { StatCard } from '@/core/ui/stats'
import {
  formatGhs,
  type FinanceMetrics,
  type FinancePeriod,
} from '@/finance/service/financeService'

interface FinanceStatsProps {
  metrics: FinanceMetrics
  period: FinancePeriod
}

function periodLabel(period: FinancePeriod): string {
  if (period === 'week') return 'This Week'
  if (period === 'month') return 'This Month'
  if (period === 'custom') return 'Custom Period'
  return 'Today'
}

function splitHint(momo: string, voucher: string): string {
  return `MoMo ${formatGhs(momo)} · Voucher ${formatGhs(voucher)}`
}

export function FinanceStats({ metrics, period }: FinanceStatsProps) {
  const label = periodLabel(period)

  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      <StatCard
        label={`Revenue ${label} (Online)`}
        value={formatGhs(metrics.revenue_period_ghs)}
        hint={splitHint(
          metrics.revenue_period_momo_ghs,
          metrics.revenue_period_voucher_ghs,
        )}
      />
      <StatCard
        label="MoMo Today (ExpressPay)"
        value={formatGhs(metrics.revenue_today_ghs)}
        hint="Successful payments only"
      />
      <StatCard
        label="Voucher Redeemed Today"
        value={formatGhs(metrics.revenue_today_voucher_ghs)}
        hint="Successful redemptions only"
      />
      <StatCard
        label="Revenue This Week"
        value={formatGhs(metrics.revenue_week_ghs)}
        hint={splitHint(
          metrics.revenue_week_momo_ghs,
          metrics.revenue_week_voucher_ghs,
        )}
      />
      <StatCard
        label="Revenue This Month"
        value={formatGhs(metrics.revenue_month_ghs)}
        hint={splitHint(
          metrics.revenue_month_momo_ghs,
          metrics.revenue_month_voucher_ghs,
        )}
      />
      <StatCard
        label={`Failed ${label}`}
        value={metrics.failed_count}
        hint={`${formatGhs(metrics.failed_amount_ghs)} shown · not counted`}
      />
    </div>
  )
}

