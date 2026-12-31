/** Schedules & Logs monitoring page with manual schedule runs (`/schedules`). */

import { useState } from 'react'

import { styles } from '@/core/global_theme/styles'
import { ScheduleForceRunModal } from '@/schedules/component/ScheduleForceRunModal'
import { SchedulesKpiStrip } from '@/schedules/component/SchedulesKpiStrip'
import { StaticSchedulesTable } from '@/schedules/component/StaticSchedulesTable'
import { TaskExecutionStream } from '@/schedules/component/TaskExecutionStream'
import { useSchedulesOverview } from '@/schedules/hook/useSchedulesOverview'
import {
  scheduleErrorMessage,
  scheduleService,
  type StaticScheduleRow,
  type TaskRunStatus,
} from '@/schedules/service/scheduleService'

export function SchedulesLogsPage() {
  const [statusFilter, setStatusFilter] = useState<TaskRunStatus | null>(null)
  const [runningTask, setRunningTask] = useState<string | null>(null)
  const [forceTarget, setForceTarget] = useState<StaticScheduleRow | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [actionNotice, setActionNotice] = useState<string | null>(null)
  const { data, isLoading, error, refresh } = useSchedulesOverview(statusFilter)

  async function executeRun(
    row: StaticScheduleRow,
    force: boolean,
  ): Promise<boolean> {
    if (runningTask) return false
    setRunningTask(row.task_name)
    setActionError(null)
    setActionNotice(null)
    try {
      const result = await scheduleService.runSchedule(row.task_name, force)
      setActionNotice(
        result.message || `${row.task_name} queued for immediate execution.`,
      )
      await refresh()
      return true
    } catch (caught: unknown) {
      setActionError(scheduleErrorMessage(caught))
      return false
    } finally {
      setRunningTask(null)
    }
  }

  function handleRun(row: StaticScheduleRow) {
    void executeRun(row, false)
  }

  function handleForceRun(row: StaticScheduleRow) {
    setActionError(null)
    setActionNotice(null)
    setForceTarget(row)
  }

  async function handleConfirmForceRun() {
    if (!forceTarget) return
    const ok = await executeRun(forceTarget, true)
    if (ok) setForceTarget(null)
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>Schedules &amp; Logs</h1>
        <p className={`m-0 ${styles.text.h5}`}>
          Monitor static Celery beat schedules, recent task executions, and run
          any schedule immediately (UTC).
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

      {actionError ? (
        <p
          role="alert"
          className="m-0 rounded-2xl border border-[color-mix(in_srgb,var(--danger)_25%,transparent)] bg-[color-mix(in_srgb,var(--danger)_7%,white)] px-5 py-3 text-sm text-[var(--danger)]"
        >
          {actionError}
        </p>
      ) : null}

      {actionNotice ? (
        <p
          role="status"
          className="m-0 rounded-2xl border border-[color-mix(in_srgb,var(--success)_25%,transparent)] bg-[color-mix(in_srgb,var(--success)_7%,white)] px-5 py-3 text-sm text-[var(--success)]"
        >
          {actionNotice}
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
          runningTask={runningTask}
          onRun={handleRun}
          onForceRun={handleForceRun}
        />
      </section>

      <ScheduleForceRunModal
        open={forceTarget !== null}
        row={forceTarget}
        isBusy={
          forceTarget !== null && runningTask === forceTarget.task_name
        }
        error={actionError}
        onClose={() => {
          if (!runningTask) setForceTarget(null)
        }}
        onConfirm={() => {
          void handleConfirmForceRun()
        }}
      />
    </div>
  )
}
