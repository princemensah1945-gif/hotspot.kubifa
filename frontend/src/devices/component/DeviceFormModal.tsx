import { PlugZap } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'

import type { Branch } from '@/branches/service/branchService'
import { DeviceProbeReport } from '@/devices/component/DeviceProbeReport'
import {
  deviceErrorMessage,
  deviceService,
  type Device,
  type DeviceProtocol,
  type HealthReport,
} from '@/devices/service/deviceService'
import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'

const DEFAULT_PORT: Record<DeviceProtocol, string> = {
  binary: '8728',
  rest: '80',
}

interface FormValues {
  branch_id: string
  host_ip: string
  protocol: DeviceProtocol
  api_port: string
  username: string
  password: string
  capacity: string
  nas_secret: string
  probe: boolean
}

/** What the form hands back to the page (create or update). */
export interface DeviceFormSubmit {
  branch_id: number
  host_ip: string
  username: string
  /** Omitted when editing and the admin did not type a new password. */
  password?: string
  protocol: DeviceProtocol
  api_port: number
  capacity: number | null
  nas_secret?: string
  probe: boolean
}

const EMPTY_VALUES: FormValues = {
  branch_id: '',
  host_ip: '',
  protocol: 'binary',
  api_port: DEFAULT_PORT.binary,
  username: 'hotspot.kubifa_api',
  password: '',
  capacity: '',
  nas_secret: '',
  probe: true,
}

function valuesFrom(device: Device | null): FormValues {
  if (!device) return { ...EMPTY_VALUES }
  return {
    branch_id: String(device.branch_id),
    host_ip: device.host_ip,
    protocol: device.protocol,
    api_port: String(device.api_port),
    username: device.username,
    // Never echoed back: the API does not return the router password.
    password: '',
    capacity: device.capacity === null ? '' : String(device.capacity),
    nas_secret: '',
    probe: false,
  }
}

const IPV4 = /^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$/

function validate(values: FormValues, isEditing: boolean): Record<string, string> {
  const errors: Record<string, string> = {}
  if (!values.branch_id) errors.branch_id = 'Select the branch this router belongs to.'
  if (!IPV4.test(values.host_ip.trim())) {
    errors.host_ip = 'Enter a valid IPv4 address (e.g. 192.168.0.159).'
  }
  if (!values.username.trim()) errors.username = 'MikroTik API username is required.'
  if (!isEditing && !values.password) errors.password = 'The router API password is required.'

  const port = Number(values.api_port)
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    errors.api_port = 'Port must be between 1 and 65535.'
  }
  if (values.capacity.trim() !== '') {
    const capacity = Number(values.capacity)
    if (!Number.isInteger(capacity) || capacity < 0) {
      errors.capacity = 'Capacity must be a whole number (0 or more).'
    }
  }
  if (values.nas_secret.trim().length > 60) {
    errors.nas_secret = 'The RADIUS secret must be at most 60 characters.'
  }
  return errors
}

interface DeviceFormModalProps {
  open: boolean
  device: Device | null
  branches: Branch[]
  isSaving: boolean
  error: string | null
  onClose: () => void
  onSubmit: (input: DeviceFormSubmit) => void
}

const FIELD_CLASS = `${styles.form.input} w-full`

function FieldError({ message, id }: { message?: string; id: string }) {
  if (!message) return null
  return (
    <p className="m-0 text-xs text-[var(--danger)]" id={id}>
      {message}
    </p>
  )
}

export function DeviceFormModal({
  open,
  device,
  branches,
  isSaving,
  error,
  onClose,
  onSubmit,
}: DeviceFormModalProps) {
  const [values, setValues] = useState<FormValues>(EMPTY_VALUES)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [isTesting, setIsTesting] = useState(false)
  const [testError, setTestError] = useState<string | null>(null)
  const [report, setReport] = useState<HealthReport | null>(null)

  const isEditing = device !== null

  useEffect(() => {
    if (!open) return
    setValues(valuesFrom(device))
    setFieldErrors({})
    setTestError(null)
    setReport(null)
  }, [open, device])

  if (!open) return null

  // Declared as a function (not an arrow) so the generic parameter is not
  // mistaken for JSX inside this .tsx file.
  function setField<K extends keyof FormValues>(field: K, value: FormValues[K]) {
    setValues((current) => ({ ...current, [field]: value }))
    setReport(null)
    setTestError(null)
    setFieldErrors((current) => {
      if (!current[field]) return current
      const next = { ...current }
      delete next[field]
      return next
    })
  }

  const handleProtocolChange = (protocol: DeviceProtocol) => {
    setValues((current) => ({
      ...current,
      protocol,
      // Only follow the default while the admin has not typed a custom port.
      api_port:
        current.api_port === DEFAULT_PORT[current.protocol]
          ? DEFAULT_PORT[protocol]
          : current.api_port,
    }))
    setReport(null)
    setTestError(null)
  }

  const connectionInput = () => ({
    host_ip: values.host_ip.trim(),
    username: values.username.trim(),
    password: values.password,
    protocol: values.protocol,
    api_port: Number(values.api_port),
    nas_secret: values.nas_secret.trim() || undefined,
    branch_name: branches.find((branch) => String(branch.id) === values.branch_id)?.name,
  })

  const handleTest = async () => {
    if (isTesting || isSaving) return
    const errors = validate(values, false)
    const blocking = Object.keys(errors).filter((key) => key !== 'capacity')
    setFieldErrors(errors)
    if (blocking.length > 0) return

    setIsTesting(true)
    setTestError(null)
    setReport(null)
    try {
      setReport(await deviceService.testConnection(connectionInput()))
    } catch (caught: unknown) {
      setTestError(deviceErrorMessage(caught))
    } finally {
      setIsTesting(false)
    }
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (isSaving) return

    const nextErrors = validate(values, isEditing)
    setFieldErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    const capacity = values.capacity.trim()
    onSubmit({
      branch_id: Number(values.branch_id),
      host_ip: values.host_ip.trim(),
      username: values.username.trim(),
      password: values.password || undefined,
      protocol: values.protocol,
      api_port: Number(values.api_port),
      capacity: capacity === '' ? null : Number(capacity),
      nas_secret: values.nas_secret.trim() || undefined,
      probe: values.probe,
    })
  }

  return (
    <ModelBase
      open={open}
      title={isEditing ? 'Edit Device' : 'Add Device'}
      description={
        isEditing
          ? 'Update the router, credentials or RADIUS secret. Changes are mirrored into the FreeRADIUS nas table.'
          : 'Register a MikroTik router. Test the connection first — saving also creates the FreeRADIUS NAS entry.'
      }
      titleId="device-form-title"
      onClose={onClose}
      isBusy={isSaving || isTesting}
      notice={
        error ? (
          <p role="alert" className={styles.form.notice}>
            {error}
          </p>
        ) : null
      }
    >
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={handleSubmit} noValidate>
        <div className="grid gap-1.5 sm:col-span-2">
          <label className={styles.form.label} htmlFor="device-branch">
            Branch
          </label>
          <select
            id="device-branch"
            className={FIELD_CLASS}
            value={values.branch_id}
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.branch_id)}
            aria-describedby={fieldErrors.branch_id ? 'device-branch-error' : undefined}
            onChange={(event) => setField('branch_id', event.target.value)}
          >
            <option value="">Select a branch…</option>
            {branches.map((branch) => (
              <option key={branch.id} value={String(branch.id)}>
                {branch.name} — {branch.location}
                {branch.is_active ? '' : ' (inactive)'}
              </option>
            ))}
          </select>
          <FieldError message={fieldErrors.branch_id} id="device-branch-error" />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="device-host">
            Router IP
          </label>
          <input
            id="device-host"
            className={`${FIELD_CLASS} font-mono`}
            value={values.host_ip}
            placeholder="192.168.0.159"
            autoFocus
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.host_ip)}
            aria-describedby={fieldErrors.host_ip ? 'device-host-error' : undefined}
            onChange={(event) => setField('host_ip', event.target.value)}
          />
          <FieldError message={fieldErrors.host_ip} id="device-host-error" />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="device-protocol">
            Transport
          </label>
          <select
            id="device-protocol"
            className={FIELD_CLASS}
            value={values.protocol}
            disabled={isSaving}
            onChange={(event) =>
              handleProtocolChange(event.target.value as DeviceProtocol)
            }
          >
            <option value="binary">Binary API (librouteros · 8728)</option>
            <option value="rest">REST API (RouterOS 7 · 80/443)</option>
          </select>
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="device-port">
            API port
          </label>
          <input
            id="device-port"
            type="number"
            min={1}
            max={65535}
            className={`${FIELD_CLASS} font-mono`}
            value={values.api_port}
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.api_port)}
            aria-describedby={fieldErrors.api_port ? 'device-port-error' : undefined}
            onChange={(event) => setField('api_port', event.target.value)}
          />
          <FieldError message={fieldErrors.api_port} id="device-port-error" />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="device-capacity">
            Capacity
          </label>
          <input
            id="device-capacity"
            type="number"
            min={0}
            className={FIELD_CLASS}
            value={values.capacity}
            placeholder="Optional"
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.capacity)}
            aria-describedby={fieldErrors.capacity ? 'device-capacity-error' : undefined}
            onChange={(event) => setField('capacity', event.target.value)}
          />
          <FieldError message={fieldErrors.capacity} id="device-capacity-error" />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="device-username">
            API username
          </label>
          <input
            id="device-username"
            className={`${FIELD_CLASS} font-mono`}
            value={values.username}
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.username)}
            aria-describedby={fieldErrors.username ? 'device-username-error' : undefined}
            onChange={(event) => setField('username', event.target.value)}
          />
          <FieldError message={fieldErrors.username} id="device-username-error" />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="device-password">
            API password
          </label>
          <input
            id="device-password"
            type="password"
            autoComplete="new-password"
            className={FIELD_CLASS}
            value={values.password}
            placeholder={isEditing ? 'Leave blank to keep current' : ''}
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.password)}
            aria-describedby={fieldErrors.password ? 'device-password-error' : undefined}
            onChange={(event) => setField('password', event.target.value)}
          />
          <FieldError message={fieldErrors.password} id="device-password-error" />
        </div>

        <div className="grid gap-1.5 sm:col-span-2">
          <label className={styles.form.label} htmlFor="device-secret">
            RADIUS shared secret
          </label>
          <input
            id="device-secret"
            className={`${FIELD_CLASS} font-mono`}
            value={values.nas_secret}
            placeholder="Leave blank to use RADIUS_SHARED_SECRET"
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.nas_secret)}
            aria-describedby={
              fieldErrors.nas_secret ? 'device-secret-error' : 'device-secret-hint'
            }
            onChange={(event) => setField('nas_secret', event.target.value)}
          />
          <p className="m-0 text-xs text-[var(--muted)]" id="device-secret-hint">
            Mirrored into <span className="font-mono">nas.secret</span>. It must match the
            secret configured on the router&apos;s RADIUS client.
          </p>
          <FieldError message={fieldErrors.nas_secret} id="device-secret-error" />
        </div>

        <label className="flex items-start gap-3 rounded-lg border border-[var(--text)] px-3.5 py-3 sm:col-span-2">
          <input
            type="checkbox"
            checked={values.probe}
            disabled={isSaving}
            className="mt-0.5 h-4 w-4 accent-[var(--accent)]"
            onChange={(event) => setField('probe', event.target.checked)}
          />
          <span>
            <span className="block text-sm font-semibold text-[var(--main-dark)]">
              Run the 7-step health check before saving
            </span>
            <span className="block text-xs text-[var(--muted)]">
              Verifies reachability, login, services, LAN/hotspot discovery, the NAS row
              and WAN connectivity.
            </span>
          </span>
        </label>

        <div className="sm:col-span-2">
          <button
            type="button"
            onClick={() => void handleTest()}
            disabled={isSaving || isTesting}
            className="inline-flex items-center gap-2 rounded-lg border border-[var(--text)] px-3.5 py-2.5 text-sm font-semibold text-[var(--main-dark)] transition hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-60"
          >
            <PlugZap className="h-4 w-4" aria-hidden="true" />
            {isTesting ? 'Testing…' : 'Test connection'}
          </button>

          {testError ? (
            <p role="alert" className={`${styles.form.notice} mt-3`}>
              {testError}
            </p>
          ) : null}

          {report ? (
            <div className="mt-4">
              <DeviceProbeReport report={report} />
            </div>
          ) : null}
        </div>

        <div className="mt-2 flex flex-col-reverse gap-2 sm:col-span-2 sm:flex-row sm:justify-end">
          <button
            type="button"
            onClick={onClose}
            disabled={isSaving || isTesting}
            className={`${styles.button.secondary} !text-gray-500`}
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSaving || isTesting}
            className={styles.button.primarySmall}
          >
            {isSaving
              ? 'Saving…'
              : isEditing
                ? 'Save changes'
                : 'Create device'}
          </button>
        </div>
      </form>
    </ModelBase>
  )
}
