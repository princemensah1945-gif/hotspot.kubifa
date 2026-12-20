import { useEffect, useState, type FormEvent } from 'react'

import type { Branch } from '@/branches/service/branchService'
import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import {
  decimalToMinor,
  minorToDecimal,
  type BillingCycle,
  type Plan,
  type PlanInput,
} from '@/plans/service/planService'

type TextField =
  | 'name'
  | 'price'
  | 'duration'
  | 'upload_speed_mbps'
  | 'download_speed_mbps'
  | 'max_devices'

interface FormValues {
  name: string
  branch_id: string
  price: string
  billing_cycle: BillingCycle
  duration: string
  upload_speed_mbps: string
  download_speed_mbps: string
  max_devices: string
  is_active: boolean
}

const EMPTY_VALUES: FormValues = {
  name: '',
  branch_id: '',
  price: '',
  billing_cycle: 'HOURS',
  duration: '12',
  upload_speed_mbps: '5',
  download_speed_mbps: '5',
  max_devices: '1',
  is_active: true,
}

function valuesFrom(plan: Plan | null): FormValues {
  if (!plan) return { ...EMPTY_VALUES }
  return {
    name: plan.name,
    branch_id: String(plan.branch_id),
    price: minorToDecimal(plan.price_minor),
    billing_cycle: plan.billing_cycle,
    duration: String(plan.duration),
    upload_speed_mbps: String(plan.upload_speed_mbps),
    download_speed_mbps: String(plan.download_speed_mbps),
    max_devices: String(plan.max_devices),
    is_active: plan.is_active,
  }
}

function parseWhole(value: string): number | null {
  const text = value.trim()
  if (!/^\d+$/.test(text)) return null
  return Number(text)
}

function validate(values: FormValues): Record<string, string> {
  const errors: Record<string, string> = {}
  if (!values.name.trim()) errors.name = 'Plan name is required.'
  if (!values.branch_id) errors.branch_id = 'Choose a branch.'

  if (decimalToMinor(values.price) === null) {
    errors.price = 'Enter a valid price, e.g. 10 or 10.50.'
  }

  const duration = parseWhole(values.duration)
  if (duration === null || duration < 1 || duration > 3650) {
    errors.duration = 'Duration must be between 1 and 3650.'
  }

  const upload = parseWhole(values.upload_speed_mbps)
  if (upload === null || upload < 1) {
    errors.upload_speed_mbps = 'Upload speed must be at least 1 Mbps.'
  }

  const download = parseWhole(values.download_speed_mbps)
  if (download === null || download < 1) {
    errors.download_speed_mbps = 'Download speed must be at least 1 Mbps.'
  }

  const devices = parseWhole(values.max_devices)
  if (devices === null || devices < 1 || devices > 100) {
    errors.max_devices = 'Max devices must be between 1 and 100.'
  }

  return errors
}

interface PlanFormModalProps {
  open: boolean
  plan: Plan | null
  branches: Branch[]
  branchName: (branchId: number) => string
  isSaving: boolean
  error: string | null
  onClose: () => void
  onSubmit: (input: PlanInput) => void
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

export function PlanFormModal({
  open,
  plan,
  branches,
  branchName,
  isSaving,
  error,
  onClose,
  onSubmit,
}: PlanFormModalProps) {
  const [values, setValues] = useState<FormValues>(EMPTY_VALUES)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  useEffect(() => {
    if (!open) return
    setValues(valuesFrom(plan))
    setFieldErrors({})
  }, [open, plan])

  if (!open) return null

  const isEditing = plan !== null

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

    const priceMinor = decimalToMinor(values.price)
    const duration = parseWhole(values.duration)
    const upload = parseWhole(values.upload_speed_mbps)
    const download = parseWhole(values.download_speed_mbps)
    const devices = parseWhole(values.max_devices)
    if (
      priceMinor === null ||
      duration === null ||
      upload === null ||
      download === null ||
      devices === null
    ) {
      return
    }

    onSubmit({
      branch_id: Number(values.branch_id),
      name: values.name.trim(),
      price_minor: priceMinor,
      billing_cycle: values.billing_cycle,
      duration,
      upload_speed_mbps: upload,
      download_speed_mbps: download,
      max_devices: devices,
      is_active: values.is_active,
    })
  }

  return (
    <ModelBase
      open={open}
      title={isEditing ? 'Edit Plan' : 'Create Plan'}
      description={
        isEditing
          ? 'Price changes apply to future purchases; existing vouchers keep their technical limits.'
          : 'Define a plan this branch can sell. Vouchers snapshot its technical limits.'
      }
      titleId="plan-form-title"
      onClose={onClose}
      isBusy={isSaving}
      notice={
        error ? (
          <p role="alert" className={styles.modal.notice}>
            {error}
          </p>
        ) : null
      }
    >
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={handleSubmit} noValidate>
        <div className="grid gap-1.5 sm:col-span-2">
          <label className={styles.form.label} htmlFor="plan-name">
            Plan Name
          </label>
          <input
            id="plan-name"
            className={FIELD_CLASS}
            value={values.name}
            autoFocus
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.name)}
            aria-describedby={fieldErrors.name ? 'plan-name-error' : undefined}
            onChange={(event) => setText('name', event.target.value)}
          />
          <FieldError message={fieldErrors.name} id="plan-name-error" />
        </div>

        <div className="grid gap-1.5 sm:col-span-2">
          <label className={styles.form.label} htmlFor="plan-branch">
            Branch
          </label>
          {isEditing ? (
            <input
              id="plan-branch"
              className={FIELD_CLASS}
              value={branchName(plan.branch_id)}
              disabled
            />
          ) : (
            <select
              id="plan-branch"
              className={FIELD_CLASS}
              value={values.branch_id}
              disabled={isSaving || branches.length === 0}
              aria-invalid={Boolean(fieldErrors.branch_id)}
              aria-describedby={
                fieldErrors.branch_id ? 'plan-branch-error' : undefined
              }
              onChange={(event) => {
                setValues((current) => ({
                  ...current,
                  branch_id: event.target.value,
                }))
                setFieldErrors((current) => {
                  if (!current.branch_id) return current
                  const next = { ...current }
                  delete next.branch_id
                  return next
                })
              }}
            >
              <option value="">Select a branch…</option>
              {branches.map((branch) => (
                <option key={branch.id} value={branch.id}>
                  {branch.name} · {branch.location}
                </option>
              ))}
            </select>
          )}
          {branches.length === 0 && !isEditing ? (
            <p className="m-0 text-xs text-[var(--muted)]">
              No active branches. Create or enable a branch first.
            </p>
          ) : null}
          <FieldError message={fieldErrors.branch_id} id="plan-branch-error" />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="plan-price">
            Price (GHS)
          </label>
          <input
            id="plan-price"
            className={`${FIELD_CLASS} font-mono`}
            value={values.price}
            inputMode="decimal"
            placeholder="10.00"
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.price)}
            aria-describedby={fieldErrors.price ? 'plan-price-error' : undefined}
            onChange={(event) => setText('price', event.target.value)}
          />
          <FieldError message={fieldErrors.price} id="plan-price-error" />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="plan-cycle">
            Billing Cycle
          </label>
          <select
            id="plan-cycle"
            className={FIELD_CLASS}
            value={values.billing_cycle}
            disabled={isSaving}
            onChange={(event) =>
              setValues((current) => ({
                ...current,
                billing_cycle: event.target.value as BillingCycle,
              }))
            }
          >
            <option value="HOURS">Hours</option>
            <option value="DAYS">Days</option>
          </select>
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="plan-duration">
            Duration ({values.billing_cycle === 'HOURS' ? 'hours' : 'days'})
          </label>
          <input
            id="plan-duration"
            className={FIELD_CLASS}
            value={values.duration}
            inputMode="numeric"
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.duration)}
            aria-describedby={
              fieldErrors.duration ? 'plan-duration-error' : undefined
            }
            onChange={(event) => setText('duration', event.target.value)}
          />
          <FieldError message={fieldErrors.duration} id="plan-duration-error" />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="plan-max-devices">
            Max Devices
          </label>
          <input
            id="plan-max-devices"
            className={FIELD_CLASS}
            value={values.max_devices}
            inputMode="numeric"
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.max_devices)}
            aria-describedby={
              fieldErrors.max_devices ? 'plan-max-devices-error' : undefined
            }
            onChange={(event) => setText('max_devices', event.target.value)}
          />
          <FieldError
            message={fieldErrors.max_devices}
            id="plan-max-devices-error"
          />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="plan-upload">
            Upload Speed (Mbps)
          </label>
          <input
            id="plan-upload"
            className={FIELD_CLASS}
            value={values.upload_speed_mbps}
            inputMode="numeric"
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.upload_speed_mbps)}
            aria-describedby={
              fieldErrors.upload_speed_mbps ? 'plan-upload-error' : undefined
            }
            onChange={(event) => setText('upload_speed_mbps', event.target.value)}
          />
          <FieldError
            message={fieldErrors.upload_speed_mbps}
            id="plan-upload-error"
          />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="plan-download">
            Download Speed (Mbps)
          </label>
          <input
            id="plan-download"
            className={FIELD_CLASS}
            value={values.download_speed_mbps}
            inputMode="numeric"
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.download_speed_mbps)}
            aria-describedby={
              fieldErrors.download_speed_mbps ? 'plan-download-error' : undefined
            }
            onChange={(event) => setText('download_speed_mbps', event.target.value)}
          />
          <FieldError
            message={fieldErrors.download_speed_mbps}
            id="plan-download-error"
          />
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
              Plan is active
            </span>
            <span className="block text-xs text-[var(--muted)]">
              Inactive plans cannot be sold or used for new vouchers.
            </span>
          </span>
        </label>

        <div className="mt-2 flex flex-col-reverse gap-2 sm:col-span-2 sm:flex-row sm:justify-end">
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
            disabled={isSaving}
            className={styles.button.primarySmall}
          >
            {isSaving ? 'Saving…' : isEditing ? 'Save changes' : 'Create plan'}
          </button>
        </div>
      </form>
    </ModelBase>
  )
}
