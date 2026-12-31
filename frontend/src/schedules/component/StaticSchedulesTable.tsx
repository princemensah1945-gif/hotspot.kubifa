/** Read-only table of all static beat schedules joined with latest runs. */

import { ChevronLeft, ChevronRight, Play, Zap } from 'lucide-react'
import { useEffect, useState } from 'react'

import { styles } from '@/core/global_theme/styles'
import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import type {
  ScheduleStatus,
  StaticScheduleRow,
} from '@/schedules/service/scheduleService'
import {
  formatDurationMs,
  formatUtcTimestamp,
} from '@/schedules/utils/format'

const PAGE_SIZE = 10

export interface StaticSchedulesTableProps {
  rows: StaticScheduleRow[]
  isLoading?: boolean
  runningTask?: string | null
  onRun?: (row: StaticScheduleRow) => void
  onForceRun?: (row: StaticScheduleRow) => void
}

function toneForStatus(status: ScheduleStatus): StatusTone {
  if (status === 'SUCCESS') return 'active'
  if (status === 'FAILURE') return 'danger'
  if (status === 'STARTED') return 'pending'
  return 'inactive'
}

function summaryForRow(row: StaticScheduleRow): string {
  if (row.safe_summary_or_error) return row.safe_summary_or_error
  if (row.status === 'STARTED') return 'in progress...'
  return '—'
}

function durationForRow(row: StaticScheduleRow): string {
  if (row.duration_ms !== null && row.duration_ms !== undefined) {
    return formatDurationMs(row.duration_ms)
  }
  return row.status === 'STARTED' ? 'in progress...' : '—'
}

export function StaticSchedulesTable({
  rows,
  isLoading = false,
  runningTask = null,
  onRun,
  onForceRun,
}: StaticSchedulesTableProps) {
  const [page, setPage] = useState(1)
  const totalPages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages)
  const visibleRows = rows.slice(
    (safePage - 1) * PAGE_SIZE,
    safePage * PAGE_SIZE,
  )
  const start = rows.length === 0 ? 0 : (safePage - 1) * PAGE_SIZE + 1
  const end = Math.min(safePage * PAGE_SIZE, rows.length)

  useEffect(() => {
    if (page > totalPages) setPage(totalPages)
  }, [page, totalPages])

  const columns: TableColumn<StaticScheduleRow>[] = [
    {
      key: 'task',
      header: 'Schedule / Task',
      headerClassName: 'w-[20%]',
      className: 'w-[20%]',
      render: (row) => (
        <div className="min-w-0">
          <p className={`m-0 break-words ${styles.table.cellActive} font-mono`}>
            {row.task_name}
          </p>
          <p className={`m-0 mt-1 break-words ${styles.table.cellMuted}`}>
            {row.description}
          </p>
        </div>
      ),
    },
    {
      key: 'cadence',
      header: 'Cadence (UTC)',
      headerClassName: 'w-[9%]',
      className: 'w-[9%]',
      render: (row) => (
        <span className={styles.table.cellActive}>{row.cadence}</span>
      ),
    },
    {
      key: 'queue',
      header: 'Queue',
      headerClassName: 'w-[7%]',
      className: 'w-[7%]',
      render: (row) => (
        <span className={`${styles.table.cellMuted} font-mono`}>
          {row.queue || '—'}
        </span>
      ),
    },
    {
      key: 'last_run',
      header: 'Last Run',
      headerClassName: 'w-[16%]',
      className: 'w-[16%]',
      render: (row) => (
        <span className={`${styles.table.cellMuted} whitespace-nowrap font-mono`}>
          {formatUtcTimestamp(row.last_run_at)}
        </span>
      ),
    },
    {
      key: 'duration',
      header: 'Duration',
      headerClassName: 'w-[8%]',
      className: 'w-[8%]',
      render: (row) => (
        <span className={`${styles.table.cellMuted} whitespace-nowrap font-mono`}>
          {durationForRow(row)}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      headerClassName: 'w-[8%]',
      className: 'w-[8%]',
      render: (row) => (
        <StatusBadge label={row.status} tone={toneForStatus(row.status)} />
      ),
    },
    {
      key: 'summary',
      header: 'Safe Summary / Error',
      headerClassName: 'w-[23%]',
      className: 'w-[23%]',
      render: (row) => (
        <span className={`m-0 mt-1 break-words ${styles.table.cellMuted}`}>
          {summaryForRow(row)}
        </span>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'w-[9%] text-right',
      className: 'w-[9%] text-right',
      render: (row) => {
        const isRunning = runningTask === row.task_name
        return (
          <TableActions>
            <ActionIconButton
              icon={Play}
              label={
                isRunning
                  ? `Queueing ${row.task_name}...`
                  : `Run ${row.task_name} now`
              }
              tone="enable"
              disabled={!onRun || isRunning}
              onClick={() => onRun?.(row)}
            />
            {row.supports_force ? (
              <ActionIconButton
                icon={Zap}
                label={
                  isRunning
                    ? `Queueing ${row.task_name} force purge...`
                    : `Force run ${row.task_name} (ignore retention window)`
                }
                tone="delete"
                disabled={!onForceRun || isRunning}
                onClick={() => onForceRun?.(row)}
              />
            ) : null}
          </TableActions>
        )
      },
    },
  ]

  return (
    <div>
      <Table
        columns={columns}
        rows={visibleRows}
        getRowKey={(row) => row.task_name}
        isLoading={isLoading && rows.length === 0}
        loadingRows={6}
        tableClassName="min-w-[1060px] table-fixed"
        title="Static Schedules & Audit Table"
        actions={
          <span className="inline-flex items-center rounded-full border border-[var(--text)] bg-[var(--bg-soft)] px-3 py-1.5 text-[11px] font-medium text-[var(--muted)]">
            Admin control · Static Celery Beat
          </span>
        }
        emptyState={
          <div className="text-center text-sm text-[var(--muted)]">
            No static Celery beat schedules are configured.
          </div>
        }
      />

      {rows.length > 0 ? (
        <div className="flex flex-col items-center gap-3 border-t border-[var(--text)] px-5 py-4 text-[var(--muted)] sm:flex-row sm:items-center sm:justify-between">
          <p className={`m-0 ${styles.table.Showing}`}>
            Showing {start} to {end} of {rows.length} entries
          </p>

          {totalPages > 1 ? (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setPage(safePage - 1)}
                disabled={safePage <= 1 || isLoading}
                aria-label="Previous page"
                className={styles.table.nextforPrev}
              >
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
              </button>
              <span className={styles.table.Showing}>
                Page {safePage} of {totalPages}
              </span>
              <button
                type="button"
                onClick={() => setPage(safePage + 1)}
                disabled={safePage >= totalPages || isLoading}
                aria-label="Next page"
                className={styles.table.nextforPrev}
              >
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
