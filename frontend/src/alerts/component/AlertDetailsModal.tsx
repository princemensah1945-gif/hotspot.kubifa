/** Read-only incident details. */

import type { ReactNode } from 'react'

import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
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

function formatDateTime(value: string | null): string {
  if (!value) return '—'
  const iso = /[Zz]|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString()
}

function Detail({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="grid gap-1">
      <span className={styles.form.label}>{label}</span>
      <span className={styles.form.input}>{value}</span>
    </div>
  )
}

export interface AlertDetailsModalProps {
  alert: Alert | null
  onClose: () => void
}

export function AlertDetailsModal({ alert, onClose }: AlertDetailsModalProps) {
  return (
    <ModelBase
      open={alert !== null}
      title="Incident details"
      description={alert ? `${alert.source} · #${alert.id}` : undefined}
      titleId="alert-details-title"
      onClose={onClose}
      panelClassName="md:max-w-2xl"
    >
      {alert ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <Detail
            label="Severity"
            value={
              <StatusBadge
                label={alert.severity}
                tone={SEVERITY_TONES[alert.severity]}
              />
            }
          />
          <Detail
            label="Status"
            value={
              <StatusBadge
                label={alert.status}
                tone={STATUS_TONES[alert.status]}
              />
            }
          />
          <Detail label="Source" value={alert.source} />
          <Detail
            label="Scope"
            value={alert.source_kind === 'device' ? 'Device' : 'System'}
          />
          <Detail
            label="Branch"
            value={
              alert.branch_id === null ? '—' : `Branch #${alert.branch_id}`
            }
          />
          <Detail
            label="Device"
            value={
              alert.device_id === null ? '—' : `Device #${alert.device_id}`
            }
          />
          <div className="grid gap-1 sm:col-span-2">
            <span className={styles.form.label}>Message</span>
            <span className={styles.form.input}>{alert.message}</span>
          </div>
          <Detail label="Created" value={formatDateTime(alert.created_at)} />
          <Detail
            label="Last updated"
            value={formatDateTime(alert.updated_at ?? alert.last_seen_at)}
          />
          <Detail
            label="Acknowledged"
            value={formatDateTime(alert.acknowledged_at)}
          />
          <Detail
            label="Snoozed until"
            value={formatDateTime(alert.snoozed_until)}
          />
          <Detail label="Resolved" value={formatDateTime(alert.resolved_at)} />
          <Detail
            label="Dedup key"
            value={
              <span className="font-mono text-xs">
                {alert.dedup_key ?? '—'}
              </span>
            }
          />
        </div>
      ) : null}

      <div className="mt-4 flex justify-end">
        <button type="button" onClick={onClose} className={styles.button.secondary}>
          Close
        </button>
      </div>
    </ModelBase>
  )
}
