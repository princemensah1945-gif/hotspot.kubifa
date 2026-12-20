import { StatCard } from '@/core/ui/stats'
import type { VoucherSummary } from '@/vouchers/service/voucherService'

interface VoucherStatsProps {
  summary: VoucherSummary
}

export function VoucherStats({ summary }: VoucherStatsProps) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard label="Total Vouchers" value={summary.total} hint="Generated" />
      <StatCard label="Unused" value={summary.unused} hint="Available" />
      <StatCard label="Used" value={summary.used} hint="Redeemed" />
      <StatCard label="Void" value={summary.void} hint="Cancelled" />
    </div>
  )
}
