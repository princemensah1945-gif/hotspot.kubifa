/**
 * Live Sessions dashboard (`/sessions`).
 *
 * Aggregates every ACTIVE router into one table, with five metric cards and
 * the four authoritative actions (kick out, reset, bypass, ban). Every action
 * is confirmed first and the backend verifies it on the router.
 */

import { useCallback, useMemo, useState } from 'react'

import { styles } from '@/core/global_theme/styles'
import { SessionConfirmModal } from '@/sessions/component/SessionConfirmModal'
import { SessionDetailsModal } from '@/sessions/component/SessionDetailsModal'
import { SessionStats } from '@/sessions/component/SessionStats'
import { SessionTable } from '@/sessions/component/SessionTable'
import { SessionTableMenu } from '@/sessions/component/SessionTableMenu'
import { useLiveSessions } from '@/sessions/hook/useLiveSessions'
import {
  sessionErrorMessage,
  sessionService,
  type LiveSession,
  type SessionAction,
  type SessionStateFilter,
  type SessionSummary,
} from '@/sessions/service/sessionService'

const EMPTY_SUMMARY: SessionSummary = {
  total_online: 0,
  active: 0,
  idle: 0,
  no_login: 0,
  bypassed: 0,
  banned: 0,
  overloaded_routers: 0,
}

function formatFetched(value: string | null | undefined): string {
  if (!value) return '—'
  const iso = /[Zz]|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

interface PendingAction {
  session: LiveSession
  action: SessionAction
}

export function LiveSessionsPage() {
  const { data, isLoading, isRefreshing, error, refresh } = useLiveSessions()

  const [search, setSearch] = useState('')
  const [stateFilter, setStateFilter] = useState<SessionStateFilter>('all')
  const [pending, setPending] = useState<PendingAction | null>(null)
  const [isBusy, setIsBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [banner, setBanner] = useState<string | null>(null)
  const [viewing, setViewing] = useState<LiveSession | null>(null)

  const summary = data?.summary ?? EMPTY_SUMMARY

  const sessions = useMemo(() => {
    const rows = data?.sessions ?? []
    const query = search.trim().toLowerCase()
    return rows.filter((session) => {
      if (stateFilter !== 'all' && session.state !== stateFilter) return false
      if (!query) return true
      return [
        session.display_name,
        session.username,
        session.mac,
        session.ip,
        session.branch_name,
        session.host_ip,
        session.plan_name,
        session.voucher_code,
      ].some((value) => (value ?? '').toLowerCase().includes(query))
    })
  }, [data, search, stateFilter])

  const openAction = useCallback(
    (session: LiveSession, action: SessionAction) => {
      setBanner(null)
      setActionError(null)
      setPending({ session, action })
    },
    [],
  )

  const closeAction = useCallback(() => {
    if (isBusy) return
    setPending(null)
    setActionError(null)
  }, [isBusy])

  const confirmAction = useCallback(async () => {
    if (!pending) return
    setIsBusy(true)
    setActionError(null)
    try {
      const result = await sessionService.act(
        pending.session.mac,
        pending.action,
        pending.session.device_id,
      )
      setPending(null)
      setBanner(result.message)
      refresh()
    } catch (caught: unknown) {
      setActionError(sessionErrorMessage(caught))
    } finally {
      setIsBusy(false)
    }
  }, [pending, refresh])

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>Live Sessions</h1>
        <p className={`m-0 ${styles.text.h5}`}>
          Real-time hotspot activity across every ACTIVE router ·{' '}
          {isLoading ? 'loading…' : `updated ${formatFetched(data?.fetched_at)}`}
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

      {banner ? (
        <p
          role="status"
          className="m-0 rounded-2xl border border-[color-mix(in_srgb,var(--success)_25%,transparent)] bg-[color-mix(in_srgb,var(--success)_8%,white)] px-5 py-3 text-sm text-[var(--success)]"
        >
          {banner}
        </p>
      ) : null}

      {data && data.errors.length > 0 ? (
        <div className="rounded-2xl border border-[color-mix(in_srgb,var(--pending)_30%,transparent)] bg-[color-mix(in_srgb,var(--pending)_8%,white)] px-5 py-3">
          <p className="m-0 text-sm font-semibold text-[var(--pending)]">
            Some routers could not be read
          </p>
          <ul className="m-0 mt-1 list-none space-y-1 p-0">
            {data.errors.map((item) => (
              <li
                key={`${item.device_id}-${item.host_ip}`}
                className={`${styles.table.cellMuted}`}
              >
                <span className="font-mono">{item.host_ip}</span>: {item.message}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <SessionStats summary={summary} />

      <SessionTable
        sessions={sessions}
        isLoading={isLoading}
        onView={setViewing}
        onAction={openAction}
        title="Session Monitor"
        actions={
          <SessionTableMenu
            search={search}
            onSearchChange={setSearch}
            stateFilter={stateFilter}
            onStateFilterChange={setStateFilter}
            onRefresh={refresh}
            isRefreshing={isRefreshing}
          />
        }
      />

      <SessionDetailsModal
        session={viewing}
        onClose={() => setViewing(null)}
      />

      <SessionConfirmModal
        open={pending !== null}
        session={pending?.session ?? null}
        action={pending?.action ?? null}
        isBusy={isBusy}
        error={actionError}
        onClose={closeAction}
        onConfirm={() => void confirmAction()}
      />
    </div>
  )
}
