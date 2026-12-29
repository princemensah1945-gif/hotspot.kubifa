/** Four top-level metrics for the Schedules & Logs page. */

import type { ReactNode } from 'react'

import { StatCard } from '@/core/ui/stats'
import type {
  SchedulesKpis,
  TaskRunStatus,
} from '@/schedules/service/scheduleService'
import { formatDurationShort } from '@/schedules/utils/format'

export interface SchedulesKpiStripProps {
  kpis: SchedulesKpis | null
  /** Active task-stream status filter, if any. */
  activeFilter?: TaskRunStatus | null
  /** Toggle a status filter on the task stream (null = show all). */
  onFilterChange?: (status: TaskRunStatus | null) => void
}

function purgeValueColor(status: SchedulesKpis['last_nightly_purge']['status']) {
  if (status === 'SUCCESS') return 'var(--success)'
  if (status === 'FAILURE') return 'var(--danger)'
  if (status === 'STARTED') return 'var(--pending)'
  return 'var(--muted)'
}

interface FilterCardProps {
  status: TaskRunStatus
  activeFilter?: TaskRunStatus | null
  onFilterChange?: (status: TaskRunStatus | null) => void
  hint: string
  children: ReactNode
}

function FilterCard({
  status,
  activeFilter,
  onFilterChange,
  hint,
  children,
}: FilterCardProps) {
  const isActive = activeFilter === status
  return (
    <button
      type="button"
      onClick={() => onFilterChange?.(isActive ? null : status)}
      aria-pressed={isActive}
      title={`${isActive ? 'Show all tasks' : `Show only ${status.toLowerCase()} tasks`}`}
      className="block w-full rounded-md text-left transition hover:opacity-95"
      data-hint={hint}
    >
      {children}
    </button>
  )
}

export function SchedulesKpiStrip({
  kpis,
  activeFilter = null,
  onFilterChange,
}: SchedulesKpiStripProps) {
  const purge = kpis?.last_nightly_purge
  const purgeStatus = purge?.status ?? 'NEVER'
  const purgeHint = `Retention purge · ${formatDurationShort(purge?.duration_ms)}`

  return (
    <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard
        label="Static Schedules"
        value={kpis ? kpis.static_schedules : '—'}
        hint="Beat entries loaded"
      />
      <FilterCard
        status="STARTED"
        activeFilter={activeFilter}
        onFilterChange={onFilterChange}
        hint="Started / in motion"
      >
        <StatCard
          label="Running Now"
          value={kpis ? kpis.running_now : '—'}
          hint="Started / in motion · click to filter"
          highlight={activeFilter === 'STARTED'}
        />
      </FilterCard>
      <FilterCard
        status="FAILURE"
        activeFilter={activeFilter}
        onFilterChange={onFilterChange}
        hint="Needs attention"
      >
        <StatCard
          label="Failed (24h)"
          value={kpis ? kpis.failed_24h : '—'}
          hint="Needs attention · click to filter"
          highlight={activeFilter === 'FAILURE'}
        />
      </FilterCard>
      <StatCard
        label="Last Nightly Purge"
        value={purgeStatus}
        hint={purgeHint}
        valueStyle={{ color: purgeValueColor(purgeStatus) }}
      />
    </section>
  )
}
