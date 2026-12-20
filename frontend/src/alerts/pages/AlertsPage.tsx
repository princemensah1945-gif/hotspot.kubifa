/**
 * Alerts & Incidents dashboard (`/alerts`).
 *
 * Cards show unresolved counts by severity; the table polls every 30 seconds.
 * Celery raises incidents; admins can acknowledge, snooze or resolve them.
 */

import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import { styles } from '@/core/global_theme/styles'
import { AlertDetailsModal } from '@/alerts/component/AlertDetailsModal'
import { AlertSnoozeModal } from '@/alerts/component/AlertSnoozeModal'
import { AlertStats } from '@/alerts/component/AlertStats'
import { AlertTable } from '@/alerts/component/AlertTable'
import { AlertTableMenu } from '@/alerts/component/AlertTableMenu'
import { useAlerts } from '@/alerts/hook/useAlerts'
import {
  alertErrorMessage,
  alertService,
  type Alert,
  type AlertRange,
  type AlertSeverity,
  type AlertSummary,
} from '@/alerts/service/alertService'

const PAGE_SIZE = 10

const EMPTY_SUMMARY: AlertSummary = {
  critical: 0,
  warning: 0,
  info: 0,
  resolved_today: 0,
}

export function AlertsPage() {
  const [severity, setSeverity] = useState<AlertSeverity | ''>('')
  const [source, setSource] = useState('')
  const [range, setRange] = useState<AlertRange>('all')
  const [page, setPage] = useState(1)

  const { data, isLoading, isRefreshing, error, refresh } = useAlerts({
    severity: severity || undefined,
    source: source || undefined,
    range,
    page,
    pageSize: PAGE_SIZE,
  })

  const [viewing, setViewing] = useState<Alert | null>(null)
  const [snoozing, setSnoozing] = useState<Alert | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [banner, setBanner] = useState<string | null>(null)

  const alerts = data?.items ?? []
  const summary = data?.summary ?? EMPTY_SUMMARY
  const total = data?.total ?? 0
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const start = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1
  const end = Math.min(page * PAGE_SIZE, total)

  useEffect(() => {
    if (page > totalPages) setPage(totalPages)
  }, [page, totalPages])

  const handleSeverity = useCallback((value: AlertSeverity | '') => {
    setSeverity(value)
    setPage(1)
  }, [])

  const handleSource = useCallback((value: string) => {
    setSource(value)
    setPage(1)
  }, [])

  const handleRange = useCallback((value: AlertRange) => {
    setRange(value)
    setPage(1)
  }, [])

  const handleAck = useCallback(
    async (alert: Alert) => {
      setBusyId(alert.id)
      setActionError(null)
      setBanner(null)
      try {
        await alertService.acknowledge(alert.id)
        setBanner(`Incident #${alert.id} acknowledged.`)
        refresh()
      } catch (caught: unknown) {
        setActionError(alertErrorMessage(caught))
      } finally {
        setBusyId(null)
      }
    },
    [refresh],
  )

  const handleResolve = useCallback(
    async (alert: Alert) => {
      setBusyId(alert.id)
      setActionError(null)
      setBanner(null)
      try {
        await alertService.resolve(alert.id)
        setBanner(`Incident #${alert.id} resolved.`)
        refresh()
      } catch (caught: unknown) {
        setActionError(alertErrorMessage(caught))
      } finally {
        setBusyId(null)
      }
    },
    [refresh],
  )

  const handleSnooze = useCallback(
    async (durationMinutes: number) => {
      if (!snoozing) return
      setBusyId(snoozing.id)
      setActionError(null)
      setBanner(null)
      try {
        await alertService.snooze(snoozing.id, durationMinutes)
        setBanner(
          `Incident #${snoozing.id} snoozed for ${durationMinutes} minute(s).`,
        )
        setSnoozing(null)
        refresh()
      } catch (caught: unknown) {
        setActionError(alertErrorMessage(caught))
      } finally {
        setBusyId(null)
      }
    },
    [refresh, snoozing],
  )

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>Alerts &amp; Incidents</h1>
        <p className={`m-0 ${styles.text.h5}`}>
          Device reachability and template drift · auto-refreshing every 30s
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

      {banner ? (
        <p
          role="status"
          className="m-0 rounded-2xl border border-[color-mix(in_srgb,var(--success)_25%,transparent)] bg-[color-mix(in_srgb,var(--success)_8%,white)] px-5 py-3 text-sm text-[var(--success)]"
        >
          {banner}
        </p>
      ) : null}

      <AlertStats summary={summary} />

      <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
        <AlertTable
          alerts={alerts}
          isLoading={isLoading}
          busyId={busyId}
          onView={setViewing}
          onAck={(alert) => void handleAck(alert)}
          onSnooze={setSnoozing}
          onResolve={(alert) => void handleResolve(alert)}
          title="Incident Log"
          actions={
            <AlertTableMenu
              severity={severity}
              onSeverityChange={handleSeverity}
              source={source}
              onSourceChange={handleSource}
              range={range}
              onRangeChange={handleRange}
              onRefresh={refresh}
              isRefreshing={isRefreshing}
            />
          }
        />

        <div className="flex flex-col items-center gap-3 border-t border-[var(--text)] px-5 py-4 text-[var(--muted)] sm:flex-row sm:items-center sm:justify-between">
          <p className={`m-0 ${styles.table.Showing}`}>
            Showing {start} to {end} of {total} entries
          </p>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPage(page - 1)}
              disabled={page <= 1 || isLoading}
              aria-label="Previous page"
              className={styles.table.nextforPrev}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </button>
            <span className={styles.table.Showing}>
              Page {page} of {totalPages}
            </span>
            <button
              type="button"
              onClick={() => setPage(page + 1)}
              disabled={page >= totalPages || isLoading}
              aria-label="Next page"
              className={styles.table.nextforPrev}
            >
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </section>

      <AlertDetailsModal alert={viewing} onClose={() => setViewing(null)} />

      <AlertSnoozeModal
        alert={snoozing}
        isBusy={snoozing !== null && busyId === snoozing.id}
        error={snoozing !== null ? actionError : null}
        onClose={() => {
          if (busyId === null) {
            setSnoozing(null)
            setActionError(null)
          }
        }}
        onConfirm={(minutes) => void handleSnooze(minutes)}
      />
    </div>
  )
}
