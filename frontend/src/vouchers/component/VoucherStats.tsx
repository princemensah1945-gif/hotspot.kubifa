import { StatCard } from '@/core/ui/stats'
import type { VoucherSummary } from '@/vouchers/service/voucherService'

interface VoucherStatsProps {
  summary: VoucherSummary
}

export function VoucherStats({ summary }: VoucherStatsProps) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-6">
      <StatCard label="Total Vouchers" value={summary.total} hint="Generated" />
      <StatCard label="In Use" value={summary.in_use} hint="Online now" />
      <StatCard label="Used" value={summary.used} hint="Offline, still valid" />
      <StatCard label="Unused" value={summary.unused} hint="Available" />
      <StatCard label="Expired" value={summary.expired} hint="Expired" />
      <StatCard label="Void" value={summary.void} hint="Cancelled" />
    </div>
  )
}
