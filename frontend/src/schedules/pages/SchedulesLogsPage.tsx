/** Read-only Schedules & Logs monitoring page (`/schedules`). */

import { useState } from 'react'

import { styles } from '@/core/global_theme/styles'
import { SchedulesKpiStrip } from '@/schedules/component/SchedulesKpiStrip'
import { StaticSchedulesTable } from '@/schedules/component/StaticSchedulesTable'
import { TaskExecutionStream } from '@/schedules/component/TaskExecutionStream'
import { useSchedulesOverview } from '@/schedules/hook/useSchedulesOverview'
import type { TaskRunStatus } from '@/schedules/service/scheduleService'

export function SchedulesLogsPage() {
  const [statusFilter, setStatusFilter] = useState<TaskRunStatus | null>(null)
  const { data, isLoading, error } = useSchedulesOverview(statusFilter)

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>Schedules &amp; Logs</h1>
        <p className={`m-0 ${styles.text.h5}`}>
          Read-only monitoring of static Celery beat schedules and recent task
          executions (UTC).
        </p>
      </header>

      {error ? (
        <p
          role="alert"
          className="m-0 rounded-2xl border border-[color-mix(in_srgb,var(--danger)_25%,transparent)] bg-[color-mix(in_srgb,var(--danger)_7%,white)] px-5 py-3 text-sm text-[var(--danger)]"
        >
          {error}
        </p>
      ) : null}

      <SchedulesKpiStrip
        kpis={data?.kpis ?? null}
        activeFilter={statusFilter}
        onFilterChange={setStatusFilter}
      />

      <TaskExecutionStream
        events={data?.stream ?? []}
        isLoading={isLoading}
        statusFilter={statusFilter}
        onClearFilter={() => setStatusFilter(null)}
      />

      <section className="rounded-2xl bg-[var(--bg-main)] shadow-none">
        <StaticSchedulesTable
          rows={data?.schedules ?? []}
          isLoading={isLoading}
        />
      </section>
    </div>
  )
}
