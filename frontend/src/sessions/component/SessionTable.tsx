/**
 * Live sessions table.
 *
 * Columns mirror the Branch Management table primitives: `Table`,
 * `TableActions`, `ActionIconButton` and `StatusBadge`.
 */

import {
  Ban,
  Eye,
  Power,
  RotateCcw,
  ShieldCheck,
  WifiOff,
} from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'

import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { styles } from '@/core/global_theme/styles'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import type {
  LiveSession,
  SessionAction,
  SessionState,
} from '@/sessions/service/sessionService'

const STATE_TONES: Record<SessionState, StatusTone> = {
  ACTIVE: 'active',
  IDLE: 'pending',
  CONNECTED: 'unknown',
  BYPASSED: 'active',
  BANNED: 'danger',
}

function formatCountdown(totalSeconds: number): string {
  const total = Math.max(0, Math.floor(totalSeconds))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = total % 60
  if (hours > 0) return `${hours}h${String(minutes).padStart(2, '0')}m`
  if (minutes > 0) return `${minutes}m${String(seconds).padStart(2, '0')}s`
  return `${seconds}s`
}

function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return '0 B'
  if (value < 1024) return `${value} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let remaining = value / 1024
  let unit = units[0]
  for (const candidate of units) {
    unit = candidate
    if (remaining < 1024) break
    remaining /= 1024
  }
  return `${remaining.toFixed(1)} ${unit}`
}

export interface SessionTableProps {
  sessions: LiveSession[]
  isLoading: boolean
  onView: (session: LiveSession) => void
  onAction: (session: LiveSession, action: SessionAction) => void
  title?: ReactNode
  actions?: ReactNode
  notice?: ReactNode
}

export function SessionTable({
  sessions,
  isLoading,
  onView,
  onAction,
  title,
  actions,
  notice,
}: SessionTableProps) {
  // Tick locally between polls so the usage countdown moves every second; the
  // 10s poll resets this offset with the authoritative server value.
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => setTick((value) => value + 1), 1000)
    return () => window.clearInterval(timer)
  }, [])
  useEffect(() => {
    setTick(0)
  }, [sessions])

  const columns: TableColumn<LiveSession>[] = [
    {
      key: 'device_user',
      header: 'Device/User',
      render: (session) => (
        <>
          <p className={`m-0 ${styles.table.cellActive}`}>
            {session.display_name}
          </p>
          <p className={`m-0 ${styles.table.cellMuted}`}>
            {session.username ?? session.comment ?? '—'}
          </p>
        </>
      ),
    },
    {
      key: 'branch_router',
      header: 'Branch/Router',
      render: (session) => (
        <>
          <p className={`m-0 ${styles.table.cellActive}`}>
            {session.branch_name ?? 'Unassigned'}
          </p>
          <p className={`m-0 font-mono ${styles.table.cellMuted}`}>
            {session.host_ip}
          </p>
        </>
      ),
    },
    {
      key: 'ip',
      header: 'Assigned IP',
      render: (session) => (
        <span className={`font-mono ${styles.table.cellActive}`}>
          {session.ip ?? '—'}
        </span>
      ),
    },
    {
      key: 'mac',
      header: 'MAC Address',
      render: (session) => (
        <span className={`font-mono ${styles.table.cellActive}`}>
          {session.mac || '—'}
        </span>
      ),
    },
    {
      key: 'connected',
      header: 'Connected',
      render: (session) => (
        <span className={styles.table.cellMuted}>
          {session.connected ?? '—'}
        </span>
      ),
    },
    {
      key: 'data',
      header: 'Data Used',
      render: (session) => (
        <div className="min-w-[150px]">
          <p className={`m-0 font-mono ${styles.table.cellActive}`}>
            {formatBytes(session.data_used_bytes)}
          </p>
          <p className={`m-0 whitespace-nowrap font-mono text-[11px] ${styles.table.cellMuted}`}>
            {/* RouterOS bytes-in = received from the client (upload),
                bytes-out = sent to the client (download). */}
            <span className="text-[var(--danger)]">
              {formatBytes(session.data_used_in)}
            </span>
            <span className="text-[var(--muted)]"> · </span>
            <span className="text-[var(--success)]">
              {formatBytes(session.data_used_out)}
            </span>
          </p>
        </div>
      ),
    },
    {
      key: 'state',
      header: 'State',
      render: (session) => (
        <StatusBadge
          label={session.state_label}
          tone={STATE_TONES[session.state]}
        />
      ),
    },
    {
      key: 'plan',
      header: 'Plan/Remaining',
      render: (session) => {
        const counting = session.state === 'ACTIVE' || session.state === 'IDLE'
        const remaining =
          session.remaining_seconds === null
            ? null
            : Math.max(
                0,
                session.remaining_seconds - (counting ? tick : 0),
              )
        return (
          <div className="min-w-[170px]">
            <p className={`m-0 whitespace-nowrap ${styles.table.cellActive}`}>
              {session.plan_name ?? '—'}
              <span
                className={`ml-1 ${
                  remaining === 0
                    ? 'font-semibold text-[var(--danger)]'
                    : styles.table.cellMuted
                }`}
              >
                / {remaining === null ? '—' : formatCountdown(remaining)}
              </span>
            </p>
            <p className={`m-0 whitespace-nowrap font-mono text-[11px] ${styles.table.cellMuted}`}>
              {session.voucher_code ?? 'No voucher'}
            </p>
          </div>
        )
      },
    },
    {
      key: 'hard_expiry',
      header: 'Hard Expiry',
      render: (session) => {
        if (!session.expires_at) {
          return <span className={styles.table.cellMuted}>-</span>
        }
        const iso = /[Zz]|[+-]\d{2}:\d{2}$/.test(session.expires_at)
          ? session.expires_at
          : `${session.expires_at}Z`
        const expires = new Date(iso)
        return (
          <span
            className={`whitespace-nowrap ${styles.table.cellActive}`}
            title="Package duration ends at this time"
          >
            {Number.isNaN(expires.getTime())
              ? '—'
              : expires.toLocaleString()}
          </span>
        )
      },
    },
    {
      key: 'fup',
      header: 'Data Cap / FUP',
      render: (session) => {
        const noLoginWithoutVoucher =
          session.state === 'CONNECTED' &&
          session.voucher_code === null &&
          session.plan_id === null
        if (noLoginWithoutVoucher) {
          return (
            <div className="flex items-center gap-1.5 whitespace-nowrap">
              <span className={styles.table.cellMuted}>-</span>
              <span className={styles.table.cellMuted}>/</span>
              <span className={styles.table.cellMuted}>-</span>
            </div>
          )
        }
        const hasCap = session.data_limit_gb !== null
        const capLabel = hasCap
          ? `${session.data_limit_gb} GB`
          : 'Unlimited'
        return (
          <div className="flex items-center gap-1.5 whitespace-nowrap">
            <span
              className={
                hasCap
                  ? styles.table.cellActive
                  : styles.table.cellMuted
              }
            >
              {capLabel}
            </span>
            <span className={styles.table.cellMuted}>/</span>
            {session.fup_enabled ? (
              <StatusBadge
                label={session.fup_throttled ? 'THROTTLED' : 'NORMAL'}
                tone={session.fup_throttled ? 'danger' : 'active'}
              />
            ) : (
              <span className={styles.table.cellMuted}>-</span>
            )}
          </div>
        )
      },
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (session) => (
        <TableActions>
          <ActionIconButton
            icon={Eye}
            label="View session"
            tone="view"
            onClick={() => onView(session)}
          />
          <ActionIconButton
            icon={Power}
            label={
              session.can_kick
                ? 'Kick out session'
                : 'No live login to kick out'
            }
            tone="disable"
            disabled={!session.can_kick}
            onClick={() => onAction(session, 'kickout')}
          />
          <ActionIconButton
            icon={RotateCcw}
            label="Reset session and RADIUS credentials"
            tone="edit"
            disabled={!session.mac}
            onClick={() => onAction(session, 'reset')}
          />
          <ActionIconButton
            icon={ShieldCheck}
            label="Bypass hotspot login"
            tone="enable"
            disabled={!session.mac}
            onClick={() => onAction(session, 'bypass')}
          />
          <ActionIconButton
            icon={Ban}
            label="Ban device"
            tone="delete"
            disabled={!session.mac}
            onClick={() => onAction(session, 'ban')}
          />
        </TableActions>
      ),
    },
  ]

  return (
    <Table
      columns={columns}
      rows={sessions}
      getRowKey={(session) =>
        `${session.device_id}-${session.mac || session.ip || 'row'}`
      }
      isLoading={isLoading}
      loadingRows={6}
      title={title}
      actions={actions}
      notice={notice}
      className="rounded-2xl bg-[var(--bg-main)] shadow-sm"
      emptyState={
        <div className="flex flex-col items-center gap-3 text-center">
          <span className="grid h-10 w-10 place-items-center rounded-full bg-[var(--bg-soft)] text-[var(--muted)]">
            <WifiOff className="h-5 w-5" aria-hidden="true" />
          </span>
          <p className={`m-0 ${styles.table.cellActive}`}>
            No devices are online right now.
          </p>
          <p className={`m-0 ${styles.table.cellMuted}`}>
            Sessions appear here as soon as a client connects to an ACTIVE
            router.
          </p>
        </div>
      }
    />
  )
}
