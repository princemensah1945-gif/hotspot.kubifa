/** Four incident metric cards. */

import { StatCard } from '@/core/ui/stats'
import type { AlertSummary } from '@/alerts/service/alertService'

export interface AlertStatsProps {
  summary: AlertSummary
}

export function AlertStats({ summary }: AlertStatsProps) {
  return (
    <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard
        label="CRITICAL"
        value={summary.critical}
        hint="Unresolved incidents"
      />
      <StatCard
        label="WARNING"
        value={summary.warning}
        hint="Unresolved incidents"
      />
      <StatCard
        label="INFO"
        value={summary.info}
        hint="Unresolved incidents"
      />
      <StatCard
        label="RESOLVED TODAY"
        value={summary.resolved_today}
        hint="Closed since midnight UTC"
      />
    </section>
  )
}
