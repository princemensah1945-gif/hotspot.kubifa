import { StatCard } from '@/core/ui/stats'
import type { PlanSummary } from '@/plans/service/planService'

interface PlanStatsProps {
  summary: PlanSummary
  activeBranches: number
}

export function PlanStats({ summary, activeBranches }: PlanStatsProps) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard label="Total Plans" value={summary.total} hint="Defined" />
      <StatCard label="Active" value={summary.active} hint="Sellable" />
      <StatCard label="Disabled" value={summary.inactive} hint="Paused" />
      <StatCard
        label="Active Branches"
        value={activeBranches}
        hint="Selling plans"
      />
    </div>
  )
}
