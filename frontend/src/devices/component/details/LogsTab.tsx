/**
 * Logs tab: the router's `/log` buffer, polled while the tab is open.
 *
 * "Real-time" here means a 5 s poll (the RouterOS API has no push channel for
 * the log buffer). The Live toggle pauses polling so an admin can read a line
 * without the table jumping.
 */

import { Pause, Play, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import type { LogEntry } from '@/devices/service/deviceService'
import {
  deviceErrorMessage,
  deviceService,
} from '@/devices/service/deviceService'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import { styles } from '@/core/global_theme/styles'

const POLL_MS = 5000
const LOG_LIMIT = 200
// 10 rows per page, matching every other registry table.
const PAGE_SIZE = 10

const SEVERITY_TONES: Record<string, StatusTone> = {
  critical: 'danger',
  error: 'danger',
  warning: 'pending',
  debug: 'unknown',
  info: 'inactive',
}

interface LogsTabProps {
  deviceId: number
}

export function LogsTab({ deviceId }: LogsTabProps) {
  const [entries, setEntries] = useState<LogEntry[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [isLive, setIsLive] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [updatedAt, setUpdatedAt] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)

    deviceService
      .logs(deviceId, LOG_LIMIT, controller.signal)
      .then((response) => {
        if (!active) return
        setEntries(response.entries)
        setUpdatedAt(new Date().toLocaleTimeString())
        setError(null)
      })
      .catch((caught: unknown) => {
        if (!active) return
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        setError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [deviceId, reloadKey])

  // Poll only while live; a hidden tab does not poll.
  useEffect(() => {
    if (!isLive) return
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        setReloadKey((key) => key + 1)
      }
    }, POLL_MS)
    return () => window.clearInterval(timer)
  }, [isLive])

  const refresh = useCallback(() => setReloadKey((key) => key + 1), [])

  const total = entries.length
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)
  const start = total === 0 ? 0 : (currentPage - 1) * PAGE_SIZE + 1
  const end = Math.min(currentPage * PAGE_SIZE, total)
  const visible = entries.slice(
    (currentPage - 1) * PAGE_SIZE,
    currentPage * PAGE_SIZE,
  )

  const columns: TableColumn<LogEntry>[] = [
    {
      key: 'time',
      header: 'Time',
      render: (entry) => (
        <span className={`${styles.table.cellMuted} font-mono whitespace-nowrap`}>
          {entry.time ?? '—'}
        </span>
      ),
    },
    {
      key: 'topic',
      header: 'Topic',
      render: (entry) => (
        <StatusBadge
          label={entry.topic}
          tone={SEVERITY_TONES[entry.severity] ?? 'inactive'}
        />
      ),
    },
    {
      key: 'message',
      header: 'Message',
      render: (entry) => (
        <span className={`${styles.table.cellActive} font-mono`}>{entry.message}</span>
      ),
    },
  ]

  return (
    <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
      <Table
        columns={columns}
        rows={visible}
        getRowKey={(entry) => entry.id}
        isLoading={isLoading && entries.length === 0}
        loadingRows={6}
        rowClassName="transition hover:bg-[var(--bg-soft)]"
        tableClassName="min-w-[820px]"
        title={`Logs · ${total}`}
        actions={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setIsLive((value) => !value)}
              aria-pressed={isLive}
              className={`inline-flex items-center gap-2 rounded-lg border px-3 py-2 text-sm font-semibold transition ${
                isLive
                  ? 'border-[color-mix(in_srgb,var(--accent)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent)_12%,white)] text-[var(--accent)]'
                  : 'border-[var(--text)] text-[var(--muted)] hover:text-[var(--main-dark)]'
              }`}
            >
              {isLive ? (
                <Pause className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Play className="h-4 w-4" aria-hidden="true" />
              )}
              {isLive ? 'Live' : 'Paused'}
            </button>
            <button
              type="button"
              onClick={refresh}
              disabled={isLoading}
              className="inline-flex items-center gap-2 rounded-lg border border-[var(--text)] px-3 py-2 text-sm font-semibold text-[var(--main-dark)] transition hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-60"
            >
              <RefreshCw
                className={`h-4 w-4 ${isLoading ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
              Refresh
            </button>
          </div>
        }
        notice={
          error ? (
            <p
              role="alert"
              className="m-0 border-b border-[color-mix(in_srgb,var(--danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,white)] px-5 py-3 text-sm text-[var(--danger)]"
            >
              {error}
            </p>
          ) : null
        }
        emptyState={
          <p className="m-0 text-center text-sm text-[var(--muted)]">
            The router log buffer is empty.
          </p>
        }
      />

      <div className="flex flex-col items-center gap-3 border-t border-[var(--text)] px-5 py-4 text-[var(--muted)] sm:flex-row sm:items-center sm:justify-between">
        <p className={`m-0 ${styles.table.Showing}`}>
          Showing {start} to {end} of {total} entries
          {updatedAt ? ` · updated ${updatedAt}` : ''}
        </p>

        {totalPages > 1 ? (
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPage(currentPage - 1)}
              disabled={currentPage <= 1}
              aria-label="Previous page"
              className={styles.table.nextforPrev}
            >
              ‹
            </button>
            <span className={styles.table.Showing}>
              Page {currentPage} of {totalPages}
            </span>
            <button
              type="button"
              onClick={() => setPage(currentPage + 1)}
              disabled={currentPage >= totalPages}
              aria-label="Next page"
              className={styles.table.nextforPrev}
            >
              ›
            </button>
          </div>
        ) : null}
      </div>
    </section>
  )
}
