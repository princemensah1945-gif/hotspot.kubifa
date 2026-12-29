/** Four top-level metrics for the Schedules & Logs page. */

import { StatCard } from '@/core/ui/stats'
import type { SchedulesKpis } from '@/schedules/service/scheduleService'
import { formatDurationShort } from '@/schedules/utils/format'

export interface SchedulesKpiStripProps {
  kpis: SchedulesKpis | null
}

function purgeValueColor(status: SchedulesKpis['last_nightly_purge']['status']) {
  if (status === 'SUCCESS') return 'var(--success)'
  if (status === 'FAILURE') return 'var(--danger)'
  if (status === 'STARTED') return 'var(--pending)'
  return 'var(--muted)'
}

export function SchedulesKpiStrip({ kpis }: SchedulesKpiStripProps) {
  const purge = kpis?.last_nightly_purge
  const purgeStatus = purge?.status ?? 'NEVER'
  const purgeHint = `00:01 UTC · ${formatDurationShort(purge?.duration_ms)}`

  return (
    <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard
        label="Static Schedules"
        value={kpis ? kpis.static_schedules : '—'}
        hint="Beat entries loaded"
      />
      <StatCard
        label="Running Now"
        value={kpis ? kpis.running_now : '—'}
        hint="Started / in motion"
      />
      <StatCard
        label="Failed (24h)"
        value={kpis ? kpis.failed_24h : '—'}
        hint="Needs attention"
      />
      <StatCard
        label="Last Nightly Purge"
        value={purgeStatus}
        hint={purgeHint}
        valueStyle={{ color: purgeValueColor(purgeStatus) }}
      />
    </section>
  )
}
