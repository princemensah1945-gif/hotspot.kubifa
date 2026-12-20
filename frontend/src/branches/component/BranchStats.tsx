import type { Branch, BranchSummary } from '@/branches/service/branchService'
import { StatCard } from '@/core/ui/stats'

interface BranchStatsProps {
  summary: BranchSummary
  branches: Branch[]
}

export function BranchStats({ summary, branches }: BranchStatsProps) {
  // `active_sessions` is the live count from the sessions snapshot; a branch
  // whose router has not been read yet counts as 0, not as "near capacity".
  const nearCapacity = branches.filter((branch) => {
    const active = branch.active_sessions ?? 0
    const maximum = branch.max_clients
    return maximum !== null && maximum > 0 && active / maximum >= 0.8
  }).length

  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard
        label="Total Branches"
        value={summary.total}
        hint="Registered"
      />
      <StatCard label="Active" value={summary.active} hint="Online" />
      <StatCard label="Inactive" value={summary.inactive} hint="Offline" />
      <StatCard label="Near Capacity" value={nearCapacity} hint="High load" />
    </div>
  )
}
