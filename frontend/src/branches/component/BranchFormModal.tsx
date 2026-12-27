import { useEffect, useState, type FormEvent } from 'react'

import type { Branch, BranchInput } from '@/branches/service/branchService'
import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import { StatusBadge } from '@/core/ui/status'

type TextField =
  | 'name'
  | 'location'
  | 'timezone'
  | 'upload_capacity_mbps'
  | 'download_capacity_mbps'
  | 'pcq_download_rate'
  | 'pcq_upload_rate'
  | 'pcq_total_limit_kib'

interface FormValues {
  name: string
  location: string
  timezone: string
  upload_capacity_mbps: string
  download_capacity_mbps: string
  pcq_download_rate: string
  pcq_upload_rate: string
  pcq_total_limit_kib: string
  is_active: boolean
}

const EMPTY_VALUES: FormValues = {
  name: '',
  location: '',
  timezone: 'UTC',
  upload_capacity_mbps: '',
  download_capacity_mbps: '',
  pcq_download_rate: '0',
  pcq_upload_rate: '0',
  pcq_total_limit_kib: '15000',
  is_active: true,
}

function optionalText(value: number | null | undefined): string {
  return value === null || value === undefined ? '' : String(value)
}

function parseMbps(value: string): number | null {
  const text = value.trim()
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return null
  const parsed = Number(text)
  return Number.isFinite(parsed) ? parsed : null
}

function optionalCapacity(value: string): number | null {
  const text = value.trim()
  if (!text) return null
  return parseMbps(text) ?? Number.NaN
}

/** PCQ rates: blank means 0 (no per-user PCQ cap). */
function parsePcqRate(value: string): number {
  const text = value.trim()
  if (!text) return 0
  return parseMbps(text) ?? Number.NaN
}

/** PCQ total buffer in KiB (required, >= 1). */
function parsePcqKib(value: string): number {
  const text = value.trim()
  return /^\d+$/.test(text) ? Number(text) : Number.NaN
}

function valuesFrom(branch: Branch | null): FormValues {
  if (!branch) return { ...EMPTY_VALUES }
  return {
    name: branch.name,
    location: branch.location,
    timezone: branch.timezone,
    upload_capacity_mbps: optionalText(branch.upload_capacity_mbps),
    download_capacity_mbps: optionalText(branch.download_capacity_mbps),
    pcq_download_rate: optionalText(branch.pcq_download_rate ?? 0),
    pcq_upload_rate: optionalText(branch.pcq_upload_rate ?? 0),
    pcq_total_limit_kib: optionalText(branch.pcq_total_limit_kib ?? 15000),
    is_active: branch.is_active,
  }
}

function validate(values: FormValues): Record<string, string> {
  const errors: Record<string, string> = {}
  if (!values.name.trim()) errors.name = 'Branch name is required.'
  if (!values.location.trim()) errors.location = 'Location is required.'
  for (const field of ['upload_capacity_mbps', 'download_capacity_mbps'] as const) {
    const parsed = optionalCapacity(values[field])
    if (
      parsed !== null &&
      (Number.isNaN(parsed) || parsed <= 0 || parsed > 100_000)
    ) {
      errors[field] =
        'Enter capacity in Mbps (greater than 0, up to 2 decimals) or leave blank.'
    }
  }
  for (const field of ['pcq_download_rate', 'pcq_upload_rate'] as const) {
    const parsed = parsePcqRate(values[field])
    if (Number.isNaN(parsed) || parsed < 0 || parsed > 100_000) {
      errors[field] =
        'Enter a per-user cap in Mbps (0 to 100,000, up to 2 decimals); 0 = no cap.'
    }
  }
  const kib = parsePcqKib(values.pcq_total_limit_kib)
  if (Number.isNaN(kib) || kib < 1 || kib > 1_000_000) {
    errors.pcq_total_limit_kib =
      'Enter the PCQ buffer in whole KiB (1 to 1,000,000).'
  }
  return errors
}

interface BranchFormModalProps {
  open: boolean
  branch: Branch | null
  isSaving: boolean
  error: string | null
  onClose: () => void
  onSubmit: (input: BranchInput) => void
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

export function BranchFormModal({
  open,
  branch,
  isSaving,
  error,
  onClose,
  onSubmit,
}: BranchFormModalProps) {
  const [values, setValues] = useState<FormValues>(EMPTY_VALUES)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  useEffect(() => {
    if (!open) return
    setValues(valuesFrom(branch))
    setFieldErrors({})
  }, [open, branch])

  if (!open) return null

  const setText = (field: TextField, value: string) => {
    setValues((current) => ({ ...current, [field]: value }))
    setFieldErrors((current) => {
      if (!current[field]) return current
      const next = { ...current }
      delete next[field]
      return next
    })
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (isSaving) return

    const nextErrors = validate(values)
    setFieldErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    const input: BranchInput = {
      name: values.name.trim(),
      location: values.location.trim(),
      timezone: values.timezone.trim() || 'UTC',
      upload_capacity_mbps: optionalCapacity(values.upload_capacity_mbps),
      download_capacity_mbps: optionalCapacity(values.download_capacity_mbps),
      pcq_download_rate: parsePcqRate(values.pcq_download_rate),
      pcq_upload_rate: parsePcqRate(values.pcq_upload_rate),
      pcq_total_limit_kib: parsePcqKib(values.pcq_total_limit_kib),
      is_active: values.is_active,
    }

    onSubmit(input)
  }

  const isEditing = branch !== null
  const pcqDown = parsePcqRate(values.pcq_download_rate)
  const pcqUp = parsePcqRate(values.pcq_upload_rate)
  const formUpload = optionalCapacity(values.upload_capacity_mbps)
  const formDownload = optionalCapacity(values.download_capacity_mbps)
  const pcqDownWarn =
    !Number.isNaN(pcqDown) &&
    formDownload !== null &&
    !Number.isNaN(formDownload) &&
    pcqDown > formDownload
  const pcqUpWarn =
    !Number.isNaN(pcqUp) &&
    formUpload !== null &&
    !Number.isNaN(formUpload) &&
    pcqUp > formUpload

  return (
    <ModelBase
      open={open}
      title={isEditing ? 'Edit Branch' : 'Add Branch'}
      description={
        isEditing
          ? 'Update the location details or disable the branch.'
          : 'Register a business location that will sell plans and vouchers.'
      }
      titleId="branch-form-title"
      onClose={onClose}
      isBusy={isSaving}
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
            <label className={styles.form.label} htmlFor="branch-name">
              Branch name
            </label>
            <input
              id="branch-name"
              className={FIELD_CLASS}
              value={values.name}
              autoFocus
              disabled={isSaving}
              aria-invalid={Boolean(fieldErrors.name)}
              aria-describedby={fieldErrors.name ? 'branch-name-error' : undefined}
              onChange={(event) => setText('name', event.target.value)}
            />
            <FieldError message={fieldErrors.name} id="branch-name-error" />
          </div>

          <div className="grid gap-1.5">
            <label className={styles.form.label} htmlFor="branch-location">
              Location
            </label>
            <input
              id="branch-location"
              className={FIELD_CLASS}
              value={values.location}
              disabled={isSaving}
              aria-invalid={Boolean(fieldErrors.location)}
              aria-describedby={fieldErrors.location ? 'branch-location-error' : undefined}
              onChange={(event) => setText('location', event.target.value)}
            />
            <FieldError message={fieldErrors.location} id="branch-location-error" />
          </div>

          <div className="grid gap-1.5">
            <label className={styles.form.label} htmlFor="branch-timezone">
              Timezone
            </label>
            <input
              id="branch-timezone"
              className={FIELD_CLASS}
              value={values.timezone}
              list="branch-timezones"
              disabled={isSaving}
              onChange={(event) => setText('timezone', event.target.value)}
            />
            <datalist id="branch-timezones">
              <option value="UTC" />
              <option value="Africa/Accra" />
              <option value="Europe/London" />
              <option value="America/New_York" />
            </datalist>
          </div>

          <div className="grid gap-1.5 sm:col-span-2">
            <span className={styles.form.label}>Hotspot subnets</span>
            <div
              className={`${FIELD_CLASS} flex min-h-[44px] items-center`}
              id="branch-subnet"
            >
              {branch && branch.hotspot_subnets.length > 0 ? (
                <div className="flex flex-wrap gap-1.5">
                  {branch.hotspot_subnets.map((subnet) => (
                    <span
                      key={subnet}
                      className="rounded-md bg-[var(--bg-soft)] px-2 py-1 font-mono text-xs text-[var(--main-dark)]"
                    >
                      {subnet}
                    </span>
                  ))}
                </div>
              ) : (
                <StatusBadge label="Unknown" tone="unknown" />
              )}
            </div>
            <p className="m-0 text-xs text-[var(--muted)]" id="branch-subnet-hint">
              Auto-detected from the router tied to this branch. First 20 usable
              IPs after each gateway are reserved for infrastructure hardware.
            </p>
          </div>

          <div className="grid gap-1.5">
            <label className={styles.form.label} htmlFor="branch-upload-capacity">
              Upload Backhaul (Mbps)
            </label>
            <input
              id="branch-upload-capacity"
              className={FIELD_CLASS}
              value={values.upload_capacity_mbps}
              inputMode="decimal"
              placeholder="e.g. 50"
              disabled={isSaving}
              aria-invalid={Boolean(fieldErrors.upload_capacity_mbps)}
              aria-describedby={
                fieldErrors.upload_capacity_mbps
                  ? 'branch-upload-capacity-error'
                  : undefined
              }
              onChange={(event) =>
                setText('upload_capacity_mbps', event.target.value)
              }
            />
            <FieldError
              message={fieldErrors.upload_capacity_mbps}
              id="branch-upload-capacity-error"
            />
          </div>

          <div className="grid gap-1.5">
            <label className={styles.form.label} htmlFor="branch-download-capacity">
              Download Backhaul (Mbps)
            </label>
            <input
              id="branch-download-capacity"
              className={FIELD_CLASS}
              value={values.download_capacity_mbps}
              inputMode="decimal"
              placeholder="e.g. 50"
              disabled={isSaving}
              aria-invalid={Boolean(fieldErrors.download_capacity_mbps)}
              aria-describedby={
                fieldErrors.download_capacity_mbps
                  ? 'branch-download-capacity-error'
                  : undefined
              }
              onChange={(event) =>
                setText('download_capacity_mbps', event.target.value)
              }
            />
            <FieldError
              message={fieldErrors.download_capacity_mbps}
              id="branch-download-capacity-error"
            />
            <p className="m-0 text-xs text-[var(--muted)]">
              Real WAN capacity. Plans above this are blocked; the router gets a
              shared PCQ queue at this limit.
            </p>
          </div>

          <div className="grid gap-1.5">
            <label
              className={styles.form.label}
              htmlFor="branch-pcq-download-rate"
            >
              Download per-user cap (Mbps)
            </label>
            <input
              id="branch-pcq-download-rate"
              className={FIELD_CLASS}
              value={values.pcq_download_rate}
              inputMode="decimal"
              placeholder="0"
              disabled={isSaving}
              aria-invalid={Boolean(fieldErrors.pcq_download_rate)}
              aria-describedby={
                fieldErrors.pcq_download_rate
                  ? 'branch-pcq-download-rate-error'
                  : undefined
              }
              onChange={(event) =>
                setText('pcq_download_rate', event.target.value)
              }
            />
            <FieldError
              message={fieldErrors.pcq_download_rate}
              id="branch-pcq-download-rate-error"
            />
            <p className="m-0 text-xs text-[var(--muted)]">
              0 = equal dynamic sharing; 20 = no user above 20 Mbps.
            </p>
            {pcqDownWarn ? (
              <p className="m-0 text-xs text-[var(--danger)]">
                Higher than the download backhaul ({formDownload} Mbps); the
                backhaul still caps the total.
              </p>
            ) : null}
          </div>

          <div className="grid gap-1.5">
            <label
              className={styles.form.label}
              htmlFor="branch-pcq-upload-rate"
            >
              Upload per-user cap (Mbps)
            </label>
            <input
              id="branch-pcq-upload-rate"
              className={FIELD_CLASS}
              value={values.pcq_upload_rate}
              inputMode="decimal"
              placeholder="0"
              disabled={isSaving}
              aria-invalid={Boolean(fieldErrors.pcq_upload_rate)}
              aria-describedby={
                fieldErrors.pcq_upload_rate
                  ? 'branch-pcq-upload-rate-error'
                  : undefined
              }
              onChange={(event) =>
                setText('pcq_upload_rate', event.target.value)
              }
            />
            <FieldError
              message={fieldErrors.pcq_upload_rate}
              id="branch-pcq-upload-rate-error"
            />
            <p className="m-0 text-xs text-[var(--muted)]">
              0 = equal dynamic sharing; 10 = no user above 10 Mbps.
            </p>
            {pcqUpWarn ? (
              <p className="m-0 text-xs text-[var(--danger)]">
                Higher than the upload backhaul ({formUpload} Mbps); the
                backhaul still caps the total.
              </p>
            ) : null}
          </div>

          <div className="grid gap-1.5 sm:col-span-2">
            <label
              className={styles.form.label}
              htmlFor="branch-pcq-total-limit"
            >
              PCQ total buffer (KiB)
            </label>
            <input
              id="branch-pcq-total-limit"
              className={FIELD_CLASS}
              value={values.pcq_total_limit_kib}
              inputMode="numeric"
              placeholder="15000"
              disabled={isSaving}
              aria-invalid={Boolean(fieldErrors.pcq_total_limit_kib)}
              aria-describedby={
                fieldErrors.pcq_total_limit_kib
                  ? 'branch-pcq-total-limit-error'
                  : undefined
              }
              onChange={(event) =>
                setText('pcq_total_limit_kib', event.target.value)
              }
            />
            <FieldError
              message={fieldErrors.pcq_total_limit_kib}
              id="branch-pcq-total-limit-error"
            />
            <p className="m-0 text-xs text-[var(--muted)]">
              50 KiB × expected concurrent users; 20 users = 1000 KiB; 300 users
              = 15000 KiB.
            </p>
          </div>

          <label className="flex items-start gap-3 rounded-lg border border-[var(--text)] px-3.5 py-3 sm:col-span-2">
            <input
              type="checkbox"
              checked={values.is_active}
              disabled={isSaving}
              className="mt-0.5 h-4 w-4 accent-[var(--accent)]"
              onChange={(event) =>
                setValues((current) => ({
                  ...current,
                  is_active: event.target.checked,
                }))
              }
            />
            <span>
              <span className="block text-sm font-semibold text-[var(--main-dark)]">
                Branch is active
              </span>
              <span className="block text-xs text-[var(--muted)]">
                Inactive branches cannot sell new plans or generate vouchers.
              </span>
            </span>
          </label>

          <div className="mt-2 flex flex-col-reverse gap-2 sm:col-span-2 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={onClose}
              disabled={isSaving}
              className={`${styles.button.secondary} !text-gray-500` }
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving}
              className={styles.button.primarySmall}
            >
              {isSaving
                ? 'Saving…'
                : isEditing
                  ? 'Save changes'
                  : 'Create branch'}
            </button>
          </div>
        </form>
    </ModelBase>
  )
}
