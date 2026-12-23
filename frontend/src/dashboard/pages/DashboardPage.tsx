/**
 * Admin Dashboard overview (`/dashboard`).
 *
 * Six cards, a Recharts revenue trend, the live-session breakdown, active
 * alerts, recent transactions and the branch quick view. The summary is polled
 * every 15s; the "Updated Xs ago" label ticks locally every second.
 */

import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import type { Alert } from '@/alerts/service/alertService'
import { styles } from '@/core/global_theme/styles'
import { SourceBadge } from '@/core/ui/source'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { StatCard } from '@/core/ui/stats'
import { Table, type TableColumn } from '@/core/ui/table'
import { RevenueTrend } from '@/dashboard/component/RevenueTrend'
import { useDashboard } from '@/dashboard/hook/useDashboard'
import type {
  BranchQuickView,
  RecentTransaction,
} from '@/dashboard/service/dashboardService'
import { RadiusStatusBadge } from '@/radius/component/RadiusStatusBadge'

const TIMEZONE = 'Africa/Accra'

const DEVICE_TONES: Record<string, StatusTone> = {
  ACTIVE: 'active',
  INACTIVE: 'danger',
  UNREACHABLE: 'danger',
  UNKNOWN: 'unknown',
}

const SEVERITY_TEXT: Record<string, string> = {
  CRITICAL: 'text-[color-mix(in_srgb,var(--danger)_80%,black)]',
  WARNING: 'text-[color-mix(in_srgb,var(--pending)_80%,black)]',
  INFO: 'text-[var(--muted)]',
}

const BANNER_TONES = {
  success:
    'border-[color-mix(in_srgb,var(--success)_16%,transparent)] bg-[color-mix(in_srgb,var(--success)_10%,white)] text-[color-mix(in_srgb,var(--success)_85%,black)]',
  warning:
    'border-[color-mix(in_srgb,var(--pending)_10%,transparent)] bg-[color-mix(in_srgb,var(--pending)_10%,white)] text-[color-mix(in_srgb,var(--pending)_85%,black)]',
  danger:
    'border-[color-mix(in_srgb,var(--danger)_12%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,white)] text-[color-mix(in_srgb,var(--danger)_85%,black)]',
} as const

function money(value: number): string {
  return `GHS ${value.toFixed(2)}`
}

/** Same timestamp format as the Finance Global Ledger. */
function ledgerTime(value: string): string {
  const iso = /[Zz]|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return '—'
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: TIMEZONE,
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(parsed)
}

function relativeTime(value: string | null): string {
  if (!value) return '—'
  const iso = /[Zz]|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`
  const stamp = new Date(iso).getTime()
  if (Number.isNaN(stamp)) return '—'
  const seconds = Math.max(0, Math.floor((Date.now() - stamp) / 1000))
  if (seconds < 60) return 'just now'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.floor(hours / 24)}d ago`
}

function greetingForHour(hour: number): string {
  if (hour < 12) return 'Good Morning'
  if (hour < 17) return 'Good Afternoon'
  return 'Good Evening'
}

export function DashboardPage() {
  const {
    summary,
    trend,
    live,
    recent,
    branches,
    alerts,
    range,
    setRange,
    isLoading,
    error,
    lastUpdated,
  } = useDashboard()

  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])

  const bannerTone = useMemo(() => {
    if (!summary) return 'warning' as const
    if (summary.critical_alerts > 0) return 'danger' as const
    if (summary.warning_alerts > 0) return 'warning' as const
    const deviceParts: string[] = summary.devices_online.split('/')
    if (
      deviceParts.length === 2 &&
      Number(deviceParts[0]) === Number(deviceParts[1]) &&
      Number(deviceParts[1]) > 0
    ) {
      return 'success' as const
    }
    return 'warning' as const
  }, [summary])

  const updatedLabel = useMemo(() => {
    if (!lastUpdated) return '—'
    const stamp = new Date(lastUpdated).getTime()
    if (Number.isNaN(stamp)) return '—'
    const seconds = Math.max(0, Math.floor((now - stamp) / 1000))
    if (seconds < 5) return 'just now'
    if (seconds < 60) return `${seconds}s ago`
    return `${Math.floor(seconds / 60)}m ago`
  }, [lastUpdated, now])

  const hour = Number(
    new Intl.DateTimeFormat('en-GB', {
      timeZone: TIMEZONE,
      hour: '2-digit',
      hour12: false,
    }).format(new Date(now)),
  )
  const greeting = greetingForHour(hour)
  const dateLabel = new Intl.DateTimeFormat('en-GB', {
    timeZone: TIMEZONE,
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  }).format(new Date(now))

  const recentColumns: TableColumn<RecentTransaction>[] = [
    {
      key: 'time',
      header: 'Time',
      render: (row) => (
        <span className={styles.table.cellActive}>{ledgerTime(row.occurred_at)}</span>
      ),
    },
    {
      key: 'user',
      header: 'User',
      render: (row) => (
        <span className={`font-mono ${styles.table.cellMuted}`}>{row.user}</span>
      ),
    },
    {
      key: 'plan',
      header: 'Plan',
      render: (row) => (
        <span className={styles.table.cellActive}>{row.plan_name ?? '—'}</span>
      ),
    },
    {
      key: 'branch',
      header: 'Branch',
      render: (row) => (
        <span className={styles.table.cellMuted}>{row.branch_name ?? '—'}</span>
      ),
    },
    {
      key: 'source',
      header: 'Source',
      render: (row) => <SourceBadge source={row.source} />,
    },
    {
      key: 'amount',
      header: 'Amount',
      render: (row) => (
        <span className={`${styles.table.cellActive} font-mono`}>
          {money(row.amount)}
        </span>
      ),
    },
  ]

  const branchColumns: TableColumn<BranchQuickView>[] = [
    {
      key: 'branch',
      header: 'Branch Name',
      render: (row) => (
        <span className={styles.table.cellActive}>{row.branch_name}</span>
      ),
    },
    {
      key: 'device_ip',
      header: 'Device IP',
      render: (row) => (
        <span className={`font-mono ${styles.table.cellMuted}`}>
          {row.device_ip ?? '—'}
        </span>
      ),
    },
    {
      key: 'users',
      header: 'Users Now',
      render: (row) => (
        <span className={`font-mono ${styles.table.cellActive}`}>
          {row.users_now}
        </span>
      ),
    },
    {
      key: 'device_status',
      header: 'Device Status',
      render: (row) => (
        <StatusBadge
          label={row.device_status}
          tone={DEVICE_TONES[row.device_status] ?? 'unknown'}
        />
      ),
    },
    {
      key: 'radius_status',
      header: 'Radius Status',
      // Same value AND same style as the RADIUS Registry: the backend already
      // reads `radius_configs.status`, so nothing is recalculated here.
      render: (row) => <RadiusStatusBadge status={row.radius_status} />,
    },
    {
      key: 'revenue',
      header: 'Revenue Today',
      render: (row) => (
        <span className={`${styles.table.cellActive} font-mono`}>
          {money(row.revenue_today)}
        </span>
      ),
    },
    {
      key: 'alerts',
      header: 'Alerts Count',
      // More than one open incident is an escalation: the count turns red.
      render: (row) => (
        <span
          className={`font-mono ${
            row.alerts_count > 1
              ? 'font-bold text-[var(--danger)]'
              : styles.table.cellActive
          }`}
        >
          {row.alerts_count}
        </span>
      ),
    },
  ]

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className={`m-0 ${styles.text.h2}`}>{greeting}</h1>
          <p className={`m-0 ${styles.text.h5}`}>
            {dateLabel} · Updated {updatedLabel}
          </p>
        </div>
      </header>

      {error ? (
        <p
          role="alert"
          className="m-0 rounded-2xl border border-[color-mix(in_srgb,var(--danger)_25%,transparent)] bg-[color-mix(in_srgb,var(--danger)_7%,white)] px-5 py-3 text-sm text-[var(--danger)]"
        >
          {error}
        </p>
      ) : null}

      <div
        className={`flex items-start gap-3 rounded-2xl border px-5 py-4 ${BANNER_TONES[bannerTone]}`}
      >
        <p className="m-0 text-sm font-medium">
          {summary?.banner_alert ??
            'No warnings. 0/0 devices online. 0 users connected.'}
        </p>
      </div>

      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7">
        <StatCard
          label="Revenue Today"
          value={money(summary?.revenue_today ?? 0)}
          hint="Successful payments"
        />
        <StatCard
          label="Active Sessions"
          value={summary?.active_sessions ?? 0}
          hint="Logged-in hotspot users"
        />
        <StatCard
          label="New Users"
          value={summary?.new_users_today ?? 0}
          hint="New MACs today"
        />
        <StatCard
          label="Devices Online"
          value={summary?.devices_online ?? '0/0'}
          hint="Active / registered"
        />
        <StatCard
          label="Critical Alerts"
          value={summary?.critical_alerts ?? 0}
          hint="Active incidents"
        />
        <StatCard
          label="Capacity"
          value={summary?.capacity ?? '0/0 Users'}
          hint="Connected / router capacity"
        />
        <StatCard
          label="Free Trials"
          value={`${summary?.free_trial_claims ?? 0}/${summary?.free_trial_daily_cap ?? 0}`}
          hint="Claims / Daily Trial Cap"
        />
      </section>

      <section className="grid grid-cols-1 gap-6 xl:h-[500px] xl:grid-cols-3 xl:items-stretch">
        <div className="min-h-0 xl:col-span-2 xl:h-full">
          <RevenueTrend
            points={trend}
            range={range}
            onRangeChange={setRange}
            isLoading={isLoading}
          />
        </div>

        <div className="flex min-h-0 flex-col gap-2 xl:h-full">
          <section className="shrink-0 rounded-2xl bg-[var(--bg-main)] p-5 shadow-sm">
            <h2 className={`m-0 ${styles.table.title}`}>Live Sessions</h2>
            <p className={`m-0 ${styles.text.h5}`}>
              Authenticated, idle and unauthenticated devices
            </p>
            <ul className="m-0 mt-4 grid list-none gap-2 p-0">
              {[
                {
                  label: 'Active browsing',
                  value: live?.active_browsing ?? 0,
                  bar: 'bg-[color-mix(in_srgb,var(--success)_12%,white)]',
                  text: 'text-[color-mix(in_srgb,var(--success)_80%,black)]',
                },
                {
                  label: 'Idle (paid)',
                  value: live?.idle_paid ?? 0,
                  bar: 'bg-[color-mix(in_srgb,var(--pending)_14%,white)]',
                  text: 'text-[color-mix(in_srgb,var(--pending)_80%,black)]',
                },
                {
                  label: 'No login',
                  value: live?.no_login ?? 0,
                  bar: 'bg-[color-mix(in_srgb,var(--danger)_12%,white)]',
                  text: 'text-[color-mix(in_srgb,var(--danger)_80%,black)]',
                },
                {
                  label: 'Bypassed',
                  value: live?.bypassed ?? 0,
                  bar: 'bg-[color-mix(in_srgb,var(--accent)_12%,white)]',
                  text: 'text-[color-mix(in_srgb,var(--accent)_80%,black)]',
                },
              ].map((item) => (
                <li
                  key={item.label}
                  className={`flex items-center justify-between gap-3 rounded-lg px-3 py-2.5 ${item.bar}`}
                >
                  <span className={`text-sm font-medium ${item.text}`}>
                    {item.label}
                  </span>
                  <span className={`font-mono text-sm font-semibold ${item.text}`}>
                    {item.value}
                  </span>
                </li>
              ))}
            </ul>
            <div className="mt-4 flex items-center justify-between border-t border-[var(--text)] pt-3">
              <span className="text-xs font-bold uppercase tracking-[0.08em] text-[var(--main-dark)]">
                TOTAL CONNECTED
              </span>
              <span className="font-mono text-sm font-bold text-[var(--main-dark)]">
                {live?.total_connected ?? 0}
              </span>
            </div>
          </section>

          <section className="flex min-h-0 flex-1 flex-col rounded-2xl bg-[var(--bg-main)] p-5 shadow-sm max-h-[360px] xl:max-h-none">
            <header className="flex items-start justify-between gap-3">
              <div>
                <h2 className={`m-0 ${styles.table.title}`}>Active Alerts</h2>
                <p className={`m-0 ${styles.text.h5}`}>
                  {alerts.length} open incident{alerts.length === 1 ? '' : 's'}
                </p>
              </div>
              <Link
                to="/alerts"
                className="text-sm font-semibold text-[var(--accent)] transition hover:text-[color-mix(in_srgb,var(--accent)_75%,black)]"
              >
                View All
              </Link>
            </header>
            {alerts.length === 0 ? (
              <p className={`m-0 mt-4 ${styles.table.cellMuted}`}>
                No active alerts.
              </p>
            ) : (
              <ul className="m-0 mt-4 min-h-0 flex-1 list-none divide-y divide-[var(--text)] overflow-y-auto overscroll-contain pr-1">
                {alerts.map((alert: Alert) => (
                  <li key={alert.id} className="py-3 first:pt-0 last:pb-0">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span className={`${styles.table.cellActive} font-semibold`}>
                        {alert.source}
                      </span>
                      <span
                        className={`text-xs font-semibold ${
                          SEVERITY_TEXT[alert.severity] ?? 'text-[var(--muted)]'
                        }`}
                      >
                        {alert.severity.toLowerCase()}
                      </span>
                      <span className={`ml-auto shrink-0 ${styles.table.cellMuted}`}>
                        {relativeTime(alert.created_at)}
                      </span>
                    </div>
                    <p className="m-0 mt-1 line-clamp-2 text-sm text-[var(--muted)]">
                      {alert.message}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </section>

      <section className="space-y-6">
        <Table
          columns={recentColumns}
          rows={recent}
          getRowKey={(row) => `${row.source}-${row.id}`}
          isLoading={isLoading}
          title="Recent Transactions"
          className="rounded-2xl bg-[var(--bg-main)] shadow-sm"
          emptyState={
            <p className={`m-0 text-center ${styles.table.cellMuted}`}>
              No successful transactions yet.
            </p>
          }
        />

        <Table
          columns={branchColumns}
          rows={branches}
          getRowKey={(row) => row.branch_id}
          isLoading={isLoading}
          title="Branch Quick View"
          className="rounded-2xl bg-[var(--bg-main)] shadow-sm"
          emptyState={
            <p className={`m-0 text-center ${styles.table.cellMuted}`}>
              No branches registered.
            </p>
          }
        />
      </section>
    </div>
  )
}
