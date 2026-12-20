/**
 * "Provision VPN" modal.
 *
 * The router is chosen from the Device Registry, not re-typed: that row already
 * owns the address, the API user and the encrypted password, so credentials
 * never live in two places (and the 7-step gate keeps them fresh).
 */

import { useEffect, useMemo, useState } from 'react'
import { X } from 'lucide-react'

import { styles } from '@/core/global_theme/styles'
import { deviceService, type Device } from '@/devices/service/deviceService'
import { vpnErrorMessage, vpnService, type VpnPeer } from '@/vpn/service/vpnService'

export interface ProvisionVpnModalProps {
  onClose: () => void
  onProvisioned: (peer: VpnPeer) => void
}

export function ProvisionVpnModal({ onClose, onProvisioned }: ProvisionVpnModalProps) {
  const [devices, setDevices] = useState<Device[]>([])
  const [deviceId, setDeviceId] = useState('')
  const [routerName, setRouterName] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    deviceService
      .list({ page: 1, pageSize: 200 }, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return
        setDevices(response.items)
        // Data arrived: drop a banner left by the aborted first pass.
        setError(null)
        const first = response.items[0]
        if (first) setDeviceId(String(first.id))
      })
      .catch(() => {
        // React StrictMode mounts the effect twice: the first request is
        // aborted on cleanup, which must not surface as a load failure.
        if (controller.signal.aborted) return
        setError('Could not load the devices.')
      })
      .finally(() => {
        if (controller.signal.aborted) return
        setIsLoading(false)
      })
    return () => controller.abort()
  }, [])

  const selected = useMemo(
    () => devices.find((device) => String(device.id) === deviceId) ?? null,
    [devices, deviceId],
  )

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selected || isSaving) return

    setError(null)
    setIsSaving(true)
    try {
      const peer = await vpnService.provision({
        device_id: selected.id,
        router_name: routerName.trim(),
      })
      onProvisioned(peer)
      onClose()
    } catch (cause) {
      setError(vpnErrorMessage(cause))
      setIsSaving(false)
    }
  }

  return (
    <div className={styles.modal.overlay} role="dialog" aria-modal="true">
      <div className="w-full max-w-lg rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] p-5 shadow-panel md:p-7">
        <div className={styles.modal.header}>
          <div>
            <h2 className={styles.modal.title}>Provision VPN</h2>
            <p className={styles.modal.description}>
              The hub generates the keys and the tunnel address; this router is
              then configured over its REST API.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSaving}
            aria-label="Close"
            className={styles.modal.close}
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        {error ? <p className={styles.form.notice}>{error}</p> : null}

        <form className="grid gap-4" onSubmit={handleSubmit}>
          <label className="grid gap-1.5">
            <span className={styles.form.label}>Router</span>
            <select
              className={styles.form.input}
              value={deviceId}
              onChange={(event) => setDeviceId(event.target.value)}
              disabled={isLoading || isSaving}
              required
            >
              {devices.length === 0 ? (
                <option value="">{isLoading ? 'Loading…' : 'No devices registered'}</option>
              ) : null}
              {devices.map((device) => (
                <option key={device.id} value={device.id}>
                  {device.host_ip} · {device.branch_name ?? `branch ${device.branch_id}`}
                </option>
              ))}
            </select>
            <span className={styles.text.hint}>
              Credentials come from Device Management — nothing is stored twice.
            </span>
          </label>

          <label className="grid gap-1.5">
            <span className={styles.form.label}>Router name (optional)</span>
            <input
              className={styles.form.input}
              value={routerName}
              onChange={(event) => setRouterName(event.target.value)}
              maxLength={120}
              placeholder={selected?.public_id ?? 'kubifa-elubo'}
              disabled={isSaving}
            />
          </label>

          <div className="mt-2 flex items-center justify-end gap-3">
            <button
              type="button"
              onClick={onClose}
              disabled={isSaving}
              className={styles.button.secondary}
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!selected || isSaving}
              className={styles.button.primarySmall}
            >
              {isSaving ? 'Provisioning…' : 'Provision VPN'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
