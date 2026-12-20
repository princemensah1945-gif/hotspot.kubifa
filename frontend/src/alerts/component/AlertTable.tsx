/** Incident table with severity, source, age and triage actions. */

import { Check, CheckCheck, Clock, Eye, ShieldAlert } from 'lucide-react'
import type { ReactNode } from 'react'

import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { styles } from '@/core/global_theme/styles'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import type {
  Alert,
  AlertSeverity,
  AlertStatus,
} from '@/alerts/service/alertService'

const SEVERITY_TONES: Record<AlertSeverity, StatusTone> = {
  CRITICAL: 'danger',
  WARNING: 'pending',
  INFO: 'unknown',
}

const STATUS_TONES: Record<AlertStatus, StatusTone> = {
  ACTIVE: 'danger',
  ACKNOWLEDGED: 'active',
  SNOOZED: 'pending',
  RESOLVED: 'inactive',
}

function relativeTime(value: string | null): string {
  if (!value) return '—'
  const timestamp = new Date(value).getTime()
  if (Number.isNaN(timestamp)) return '—'
  const seconds = Math.max(0, Math.round((Date.now() - timestamp) / 1000))
  if (seconds < 60) return 'just now'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.round(hours / 24)
  if (days < 30) return `${days}d ago`
  return new Date(value).toLocaleDateString()
}

export interface AlertTableProps {
  alerts: Alert[]
  isLoading: boolean
  busyId: number | null
  onView: (alert: Alert) => void
  onAck: (alert: Alert) => void
  onSnooze: (alert: Alert) => void
  onResolve: (alert: Alert) => void
  title?: ReactNode
  actions?: ReactNode
  notice?: ReactNode
}

export function AlertTable({
  alerts,
  isLoading,
  busyId,
  onView,
  onAck,
  onSnooze,
  onResolve,
  title,
  actions,
  notice,
}: AlertTableProps) {
  const columns: TableColumn<Alert>[] = [
    {
      key: 'severity',
      header: 'Severity',
      render: (alert) => (
        <StatusBadge
          label={alert.severity}
          tone={SEVERITY_TONES[alert.severity]}
        />
      ),
    },
    {
      key: 'source',
      header: 'Source',
      render: (alert) => (
        <>
          <p className={`m-0 ${styles.table.cellActive}`}>{alert.source}</p>
          <p className={`m-0 ${styles.table.cellMuted}`}>
            {alert.source_kind === 'device' ? 'Device' : 'System'}
          </p>
        </>
      ),
    },
    {
      key: 'message',
      header: 'Message',
      render: (alert) => (
        <p
          className={`m-0 max-w-[420px] truncate ${styles.table.cellActive}`}
          title={alert.message}
        >
          {alert.message}
        </p>
      ),
    },
    {
      key: 'age',
      header: 'Age',
      render: (alert) => (
        <span className={styles.table.cellMuted}>
          {relativeTime(alert.created_at)}
        </span>
      ),
    },
    {
      key: 'updated',
      header: 'Last Updated',
      render: (alert) => (
        <span className={styles.table.cellMuted}>
          {relativeTime(alert.updated_at ?? alert.last_seen_at)}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (alert) => (
        <StatusBadge label={alert.status} tone={STATUS_TONES[alert.status]} />
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (alert) => {
        const isBusy = busyId === alert.id
        const isResolved = alert.status === 'RESOLVED'
        return (
          <TableActions>
            <ActionIconButton
              icon={Eye}
              tone="view"
              label="View incident"
              title="View details"
              disabled={isBusy}
              onClick={() => onView(alert)}
            />
            <ActionIconButton
              icon={Check}
              tone="enable"
              label="Acknowledge incident"
              title="Acknowledge"
              disabled={
                isBusy ||
                isResolved ||
                alert.status === 'ACKNOWLEDGED'
              }
              onClick={() => onAck(alert)}
            />
            <ActionIconButton
              icon={Clock}
              tone="edit"
              label="Snooze incident"
              title="Snooze"
              disabled={isBusy || isResolved}
              onClick={() => onSnooze(alert)}
            />
            <ActionIconButton
              icon={CheckCheck}
              tone="enable"
              label="Resolve incident"
              title="Resolve"
              disabled={isBusy || isResolved}
              onClick={() => onResolve(alert)}
            />
          </TableActions>
        )
      },
    },
  ]

  return (
    <Table
      columns={columns}
      rows={alerts}
      getRowKey={(alert) => alert.id}
      isLoading={isLoading}
      loadingRows={6}
      title={title}
      actions={actions}
      notice={notice}
      emptyState={
        <div className="flex flex-col items-center gap-3 text-center">
          <span className="grid h-10 w-10 place-items-center rounded-full bg-[var(--bg-soft)] text-[var(--muted)]">
            <ShieldAlert className="h-5 w-5" aria-hidden="true" />
          </span>
          <p className={`m-0 ${styles.table.cellActive}`}>
            No incidents match these filters.
          </p>
          <p className={`m-0 ${styles.table.cellMuted}`}>
            Device offline and HTML mismatch alerts appear here automatically.
          </p>
        </div>
      }
    />
  )
}
