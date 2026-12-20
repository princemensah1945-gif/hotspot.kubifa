/** Create / edit / view modal for a RADIUS configuration. */

import { Loader2, X } from 'lucide-react'
import { useEffect, useState } from 'react'

import type { RadiusConfig } from '@/radius/service/radiusService'
import { styles } from '@/core/global_theme/styles'

export interface RadiusFormValues {
  name: string
  server_ip: string
  secret: string
  auth_port: number
  acct_port: number
}

interface RadiusFormModalProps {
  open: boolean
  /** null => create. */
  config: RadiusConfig | null
  readOnly?: boolean
  isSaving: boolean
  error: string | null
  onClose: () => void
  onSubmit: (values: RadiusFormValues) => void
}

export function RadiusFormModal({
  open,
  config,
  readOnly = false,
  isSaving,
  error,
  onClose,
  onSubmit,
}: RadiusFormModalProps) {
  const [name, setName] = useState('')
  const [serverIp, setServerIp] = useState('')
  const [secret, setSecret] = useState('')
  const [authPort, setAuthPort] = useState('1812')
  const [acctPort, setAcctPort] = useState('1813')

  useEffect(() => {
    if (!open) return
    setName(config?.name ?? '')
    setServerIp(config?.server_ip ?? '')
    setSecret('')
    setAuthPort(String(config?.auth_port ?? 1812))
    setAcctPort(String(config?.acct_port ?? 1813))
  }, [open, config])

  if (!open) return null

  const isEditing = config !== null
  const title = readOnly ? 'View RADIUS Config' : isEditing ? 'Edit RADIUS Config' : 'New RADIUS Config'

  return (
    <div className={styles.modal.overlay} role="dialog" aria-modal="true">
      <div className={styles.modal.panel}>
        <div className={styles.modal.header}>
          <div>
            <h2 className={styles.modal.title}>{title}</h2>
            <p className={styles.modal.description}>
              {readOnly
                ? 'Read-only view. Applying this configuration pushes it to the router and mirrors the secret into nas.'
                : 'Applying this configuration posts it to /radius/add on the router and mirrors the secret into the nas table.'}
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

        {error ? <p className={styles.modal.notice}>{error}</p> : null}

        <div className="grid gap-3">
          <label className="grid gap-1.5">
            <span className={styles.form.label}>Name</span>
            <input
              type="text"
              value={name}
              onChange={(event) => setName(event.target.value)}
              readOnly={readOnly}
              disabled={isSaving}
              className={styles.form.input}
              placeholder="Primary RADIUS"
            />
          </label>

          <label className="grid gap-1.5">
            <span className={styles.form.label}>Server address</span>
            <input
              type="text"
              value={serverIp}
              onChange={(event) => setServerIp(event.target.value)}
              readOnly={readOnly}
              disabled={isSaving}
              className={`${styles.form.input} font-mono`}
              placeholder="freeradius or 192.168.0.10"
            />
          </label>

          <label className="grid gap-1.5">
            <span className={styles.form.label}>Shared secret</span>
            <input
              type="password"
              value={secret}
              onChange={(event) => setSecret(event.target.value)}
              readOnly={readOnly}
              disabled={isSaving}
              className={`${styles.form.input} font-mono`}
              placeholder={
                isEditing
                  ? 'Leave blank to keep the current secret'
                  : 'Shared secret'
              }
              autoComplete="new-password"
            />
          </label>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="grid gap-1.5">
              <span className={styles.form.label}>Auth port</span>
              <input
                type="number"
                min={1}
                max={65535}
                value={authPort}
                onChange={(event) => setAuthPort(event.target.value)}
                readOnly={readOnly}
                disabled={isSaving}
                className={styles.form.input}
              />
            </label>
            <label className="grid gap-1.5">
              <span className={styles.form.label}>Accounting port</span>
              <input
                type="number"
                min={1}
                max={65535}
                value={acctPort}
                onChange={(event) => setAcctPort(event.target.value)}
                readOnly={readOnly}
                disabled={isSaving}
                className={styles.form.input}
              />
            </label>
          </div>
        </div>

        <div className="mt-5 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={isSaving}
            className={styles.button.secondary}
          >
            {readOnly ? 'Close' : 'Cancel'}
          </button>
          {readOnly ? null : (
            <button
              type="button"
              onClick={() =>
                onSubmit({
                  name,
                  server_ip: serverIp,
                  secret,
                  auth_port: Number(authPort),
                  acct_port: Number(acctPort),
                })
              }
              disabled={
                isSaving ||
                !name.trim() ||
                !serverIp.trim() ||
                (config === null && !secret.trim())
              }
              className={styles.button.primarySmall}
            >
              <span className="inline-flex items-center gap-2">
                {isSaving ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : null}
                {isEditing ? 'Save changes' : 'Create configuration'}
              </span>
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
