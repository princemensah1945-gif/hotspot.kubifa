/** Read-only details for one live session. */

import type { ReactNode } from 'react'

import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import type {
  LiveSession,
  SessionState,
} from '@/sessions/service/sessionService'
import { formatRemaining, isExpired } from '@/sessions/utils/remaining'

const STATE_TONES: Record<SessionState, StatusTone> = {
  ACTIVE: 'active',
  IDLE: 'pending',
  CONNECTED: 'unknown',
  BYPASSED: 'active',
  BANNED: 'danger',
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

function Detail({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="grid gap-1">
      <span className={styles.form.label}>{label}</span>
      <span className={styles.form.input}>{value}</span>
    </div>
  )
}

export interface SessionDetailsModalProps {
  session: LiveSession | null
  onClose: () => void
}

export function SessionDetailsModal({
  session,
  onClose,
}: SessionDetailsModalProps) {
  return (
    <ModelBase
      open={session !== null}
      title="Session details"
      description={
        session ? `${session.display_name} · ${session.mac}` : undefined
      }
      titleId="session-details-title"
      onClose={onClose}
      panelClassName="md:max-w-2xl"
    >
      {session ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <Detail
            label="State"
            value={
              <StatusBadge
                label={session.state_label}
                tone={STATE_TONES[session.state]}
              />
            }
          />
          <Detail
            label="Branch / Router"
            value={
              <>
                {session.branch_name ?? 'Unassigned'}
                <span className="block font-mono text-xs text-[var(--muted)]">
                  {session.host_ip}
                </span>
              </>
            }
          />
          <Detail
            label="Assigned IP"
            value={<span className="font-mono">{session.ip ?? '—'}</span>}
          />
          <Detail
            label="MAC address"
            value={<span className="font-mono">{session.mac}</span>}
          />
          <Detail label="Hostname" value={session.hostname ?? '—'} />
          <Detail label="Username" value={session.username ?? '—'} />
          <Detail label="Connected" value={session.connected ?? '—'} />
          <Detail
            label="Data used"
            value={
              <span className="font-mono">
                {formatBytes(session.bytes_in + session.bytes_out)}
                <span className="mt-1 block text-xs">
                  <span className="text-[var(--danger)]">
                    Upload {formatBytes(session.bytes_in)}
                  </span>
                  <span className="text-[var(--muted)]"> · </span>
                  <span className="text-[var(--success)]">
                    Download {formatBytes(session.bytes_out)}
                  </span>
                </span>
              </span>
            }
          />
          <Detail
            label="Plan"
            value={
              <>
                {session.plan_name ?? '—'}
                <span
                  className={`block text-xs ${
                    isExpired(session.expires_at)
                      ? 'font-semibold text-[var(--danger)]'
                      : 'text-[var(--muted)]'
                  }`}
                >
                  {formatRemaining(session.expires_at)}
                </span>
              </>
            }
          />
          <Detail
            label="Voucher"
            value={
              <span className="font-mono">{session.voucher_code ?? '—'}</span>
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
