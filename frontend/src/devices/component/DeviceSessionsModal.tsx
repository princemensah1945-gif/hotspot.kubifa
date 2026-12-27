/**
 * Live hotspot sessions for one device (`GET /devices/{id}/sessions`).
 *
 * Read-only: the endpoint queries the router directly and never writes, so the
 * modal only needs its own fetch/refresh cycle.
 */

import { Loader2, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import {
  deviceErrorMessage,
  deviceService,
  type ActiveSessionsResponse,
  type Device,
} from '@/devices/service/deviceService'
import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'

interface DeviceSessionsModalProps {
  device: Device | null
  onClose: () => void
}

function formatBytes(value: number | null): string {
  if (value === null) return '—'
  if (value < 1024) return `${value} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let remaining = value / 1024
  let unit = units[0]
  for (const candidate of units) {
    unit = candidate
    if (remaining < 1024) break
    remaining /= 1024
  }
  return `${remaining.toFixed(1)} ${unit ?? 'B'}`
}

export function DeviceSessionsModal({ device, onClose }: DeviceSessionsModalProps) {
  const [data, setData] = useState<ActiveSessionsResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)

  const deviceId = device?.id ?? null

  const load = useCallback(
    async (signal?: AbortSignal) => {
      if (deviceId === null) return
      setIsLoading(true)
      setError(null)
      try {
        const response = await deviceService.sessions(deviceId, signal)
        if (!signal?.aborted) setData(response)
      } catch (caught: unknown) {
        if (signal?.aborted) return
        setError(deviceErrorMessage(caught))
      } finally {
        if (!signal?.aborted) setIsLoading(false)
      }
    },
    [deviceId],
  )

  useEffect(() => {
    if (deviceId === null) {
      setData(null)
      setError(null)
      return
    }
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [deviceId, load])

  const sessions = data?.sessions ?? []

  return (
    <ModelBase
      open={device !== null}
      title="Active Sessions"
      description={
        device ? `${device.host_ip} · live hotspot sessions` : undefined
      }
      titleId="device-sessions-title"
      onClose={onClose}
      isBusy={isLoading}
      notice={
        error ? (
          <p role="alert" className={styles.modal.notice}>
            {error}
          </p>
        ) : null
      }
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <p className={`m-0 ${styles.text.label}`}>
          {isLoading ? 'Loading sessions…' : `${data?.total ?? 0} connected`}
        </p>
        <button
          type="button"
          onClick={() => void load()}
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

      {isLoading && sessions.length === 0 ? (
        <div className="flex items-center gap-3 rounded-lg bg-[var(--bg-soft)] px-4 py-6">
          <Loader2 className="h-5 w-5 animate-spin text-[var(--accent)]" aria-hidden="true" />
          <p className="m-0 text-sm text-[var(--muted)]">Querying the router…</p>
        </div>
      ) : null}

      {!isLoading && sessions.length === 0 ? (
        <p className="m-0 rounded-lg bg-[var(--bg-soft)] px-4 py-6 text-center text-sm text-[var(--muted)]">
          No hotspot sessions are active on this router.
        </p>
      ) : null}

      {sessions.length > 0 ? (
        <div className="overflow-x-auto rounded-lg border border-[var(--text)]">
          <table className="w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-[var(--text)]">
                {['User', 'IP', 'MAC', 'Uptime', 'In', 'Out'].map((header) => (
                  <th
                    key={header}
                    className={`${styles.table.header} px-3 py-3 text-left whitespace-nowrap`}
                  >
                    {header}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--text)]">
              {sessions.map((session) => (
                <tr key={session.session_id || `${session.username}-${session.ip_address}`}>
                  <td className={`${styles.table.cellActive} px-3 py-2.5 font-mono`}>
                    {session.username || '—'}
                  </td>
                  <td className={`${styles.table.cellMuted} px-3 py-2.5 font-mono`}>
                    {session.ip_address ?? '—'}
                  </td>
                  <td className={`${styles.table.cellMuted} px-3 py-2.5 font-mono`}>
                    {session.mac_address ?? '—'}
                  </td>
                  <td className={`${styles.table.cellMuted} px-3 py-2.5`}>
                    {session.uptime ?? '—'}
                  </td>
                  <td className={`${styles.table.cellMuted} px-3 py-2.5 font-mono`}>
                    {formatBytes(session.data_used_in ?? session.bytes_in)}
                  </td>
                  <td className={`${styles.table.cellMuted} px-3 py-2.5 font-mono`}>
                    {formatBytes(session.data_used_out ?? session.bytes_out)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <div className="mt-4 flex justify-end">
        <button
          type="button"
          onClick={onClose}
          disabled={isLoading}
          className={styles.button.secondary}
        >
          Close
        </button>
      </div>
    </ModelBase>
  )
}
