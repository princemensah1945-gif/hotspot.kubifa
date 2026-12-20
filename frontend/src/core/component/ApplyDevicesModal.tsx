/**
 * Reusable "apply to devices" modal.
 *
 * Loads the ACTIVE devices from the Devices API and lets the admin tick the
 * routers a template or RADIUS config should be pushed to.
 */

import { Loader2, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'

import {
  deviceErrorMessage,
  deviceService,
  type Device,
} from '@/devices/service/deviceService'
import { styles } from '@/core/global_theme/styles'

interface ApplyDevicesModalProps {
  open: boolean
  title: string
  description: string
  confirmLabel: string
  isBusy: boolean
  error: string | null
  onClose: () => void
  onApply: (deviceIds: number[]) => void
}

export function ApplyDevicesModal({
  open,
  title,
  description,
  confirmLabel,
  isBusy,
  error,
  onClose,
  onApply,
}: ApplyDevicesModalProps) {
  const [devices, setDevices] = useState<Device[]>([])
  const [selected, setSelected] = useState<number[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return

    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setLoadError(null)
    setSelected([])

    deviceService
      .list({ status: 'ACTIVE', pageSize: 200 }, controller.signal)
      .then((response) => {
        if (active) setDevices(response.items)
      })
      .catch((caught: unknown) => {
        if (!active) return
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        setLoadError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [open])

  const allSelected = useMemo(
    () => devices.length > 0 && selected.length === devices.length,
    [devices.length, selected.length],
  )

  const toggle = useCallback((deviceId: number) => {
    setSelected((current) =>
      current.includes(deviceId)
        ? current.filter((id) => id !== deviceId)
        : [...current, deviceId],
    )
  }, [])

  const toggleAll = useCallback(() => {
    setSelected((current) =>
      current.length === devices.length ? [] : devices.map((device) => device.id),
    )
  }, [devices])

  if (!open) return null

  return (
    <div className={styles.modal.overlay} role="dialog" aria-modal="true">
      <div className={styles.modal.panel}>
        <div className={styles.modal.header}>
          <div>
            <h2 className={styles.modal.title}>{title}</h2>
            <p className={styles.modal.description}>{description}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isBusy}
            aria-label="Close"
            className={styles.modal.close}
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        {loadError ? <p className={styles.modal.notice}>{loadError}</p> : null}
        {error ? <p className={styles.modal.notice}>{error}</p> : null}

        {isLoading ? (
          <p className="m-0 flex items-center gap-2 py-6 text-sm text-[var(--muted)]">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            Loading ACTIVE devices…
          </p>
        ) : devices.length === 0 ? (
          <p className="m-0 py-6 text-sm text-[var(--muted)]">
            No ACTIVE devices are available. Probe a device first so it can be
            selected here.
          </p>
        ) : (
          <>
            <label className="mb-2 flex items-center gap-2 text-sm font-semibold text-[var(--main-dark)]">
              <input
                type="checkbox"
                checked={allSelected}
                onChange={toggleAll}
                disabled={isBusy}
              />
              Select all ({devices.length})
            </label>

            <ul className="m-0 grid max-h-[45vh] list-none gap-1 overflow-y-auto p-0">
              {devices.map((device) => (
                <li key={device.id}>
                  <label className="flex cursor-pointer items-center gap-3 rounded-lg border border-[var(--text)] px-3 py-2.5">
                    <input
                      type="checkbox"
                      checked={selected.includes(device.id)}
                      onChange={() => toggle(device.id)}
                      disabled={isBusy}
                    />
                    <span className="grid">
                      <span className="text-sm font-semibold text-[var(--main-dark)]">
                        {device.host_ip}
                      </span>
                      <span className="text-xs text-[var(--muted)]">
                        {device.branch_name ?? `Branch ${device.branch_id}`} ·{' '}
                        {device.os_version ?? device.protocol}
                      </span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          </>
        )}

        <div className="mt-5 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={isBusy}
            className={styles.button.secondary}
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => onApply(selected)}
            disabled={isBusy || selected.length === 0}
            className={styles.button.primarySmall}
          >
            <span className="inline-flex items-center gap-2">
              {isBusy ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : null}
              {confirmLabel} ({selected.length})
            </span>
          </button>
        </div>
      </div>
    </div>
  )
}
