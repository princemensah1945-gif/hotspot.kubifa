import { useEffect, useState, type FormEvent } from 'react'

import type { Branch } from '@/branches/service/branchService'
import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import {
  decimalToMinor,
  minorToDecimal,
  type BillingCycle,
  type TrialPolicy,
  type Plan,
  type PlanInput,
  type PlanType,
} from '@/plans/service/planService'

type BurstMode = 'OFF' | '2' | '3' | '5' | '10' | 'CUSTOM'

type TextField =
  | 'name'
  | 'price'
  | 'duration'
  | 'upload_speed_mbps'
  | 'download_speed_mbps'
  | 'max_devices'
  | 'idle_timeout_minutes'
  | 'data_limit_gb'
  | 'burst_upload_mbps'
  | 'burst_download_mbps'
  | 'burst_threshold_upload_mbps'
  | 'burst_threshold_download_mbps'
  | 'burst_time_seconds'
  | 'fup_trigger_gb'
  | 'fup_reduced_upload_mbps'
  | 'fup_reduced_download_mbps'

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
  plan_type: PlanType
  after_trial_policy: TrialPolicy
  trial_daily_cap: string
  trial_cooldown_hours: string
  idle_timeout_minutes: string
  data_limit_gb: string
  burst_mode: BurstMode
  burst_upload_mbps: string
  burst_download_mbps: string
  burst_threshold_upload_mbps: string
  burst_threshold_download_mbps: string
  burst_time_seconds: string
  fup_enabled: boolean
  fup_trigger_gb: string
  fup_reduced_upload_mbps: string
  fup_reduced_download_mbps: string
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
  plan_type: 'PAID',
  after_trial_policy: 'CUT_OFF',
  trial_daily_cap: '50',
  trial_cooldown_hours: '24',
  idle_timeout_minutes: '15',
  data_limit_gb: '',
  burst_mode: 'OFF',
  burst_upload_mbps: '',
  burst_download_mbps: '',
  burst_threshold_upload_mbps: '',
  burst_threshold_download_mbps: '',
  burst_time_seconds: '10',
  fup_enabled: false,
  fup_trigger_gb: '',
  fup_reduced_upload_mbps: '',
  fup_reduced_download_mbps: '',
}

function optionalText(value: number | null): string {
  return value === null ? '' : String(value)
}

function burstModeFrom(plan: Plan): BurstMode {
  if (!plan.burst_enabled) return 'OFF'
  if ([2, 3, 5, 10].includes(plan.burst_multiplier ?? -1)) {
    return String(plan.burst_multiplier) as BurstMode
  }
  return 'CUSTOM'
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
    plan_type: plan.plan_type,
    after_trial_policy: plan.after_trial_policy ?? 'CUT_OFF',
    trial_daily_cap: String(plan.trial_daily_cap ?? 50),
    trial_cooldown_hours: String(plan.trial_cooldown_hours ?? 24),
    idle_timeout_minutes: optionalText(plan.idle_timeout_minutes),
    data_limit_gb: optionalText(plan.data_limit_gb),
    burst_mode: burstModeFrom(plan),
    burst_upload_mbps: optionalText(plan.burst_upload_mbps),
    burst_download_mbps: optionalText(plan.burst_download_mbps),
    burst_threshold_upload_mbps: optionalText(
      plan.burst_threshold_upload_mbps,
    ),
    burst_threshold_download_mbps: optionalText(
      plan.burst_threshold_download_mbps,
    ),
    burst_time_seconds: optionalText(plan.burst_time_seconds),
    fup_enabled: plan.fup_enabled,
    fup_trigger_gb: optionalText(plan.fup_trigger_gb),
    fup_reduced_upload_mbps: optionalText(plan.fup_reduced_upload_mbps),
    fup_reduced_download_mbps: optionalText(plan.fup_reduced_download_mbps),
  }
}

function parseWhole(value: string): number | null {
  const text = value.trim()
  if (!/^\d+$/.test(text)) return null
  return Number(text)
}

function parseMbps(value: string): number | null {
  const text = value.trim()
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return null
  const parsed = Number(text)
  return Number.isFinite(parsed) ? parsed : null
}

function optionalWhole(value: string): number | null {
  const text = value.trim()
  if (!text) return null
  return /^\d+$/.test(text) ? Number(text) : Number.NaN
}

/**
 * Decimal GB limit: accepts 7.7, 8.2, 8.5, 0.5, 10 (up to 2 decimals).
 * Blank = unlimited. Anything else returns NaN so validation rejects it.
 */
export function parseDataLimitGb(value: string): number | null {
  const text = value.trim()
  if (!text) return null
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return Number.NaN
  const parsed = Number(text)
  if (!Number.isFinite(parsed) || parsed <= 0 || parsed > 1_000_000) {
    return Number.NaN
  }
  return parsed
}

function validate(
  values: FormValues,
  branches: Branch[],
): Record<string, string> {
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

  const upload = parseMbps(values.upload_speed_mbps)
  if (upload === null || upload <= 0) {
    errors.upload_speed_mbps =
      'Upload speed must be greater than 0 Mbps (up to 2 decimal places).'
  }

  const download = parseMbps(values.download_speed_mbps)
  if (download === null || download <= 0) {
    errors.download_speed_mbps =
      'Download speed must be greater than 0 Mbps (up to 2 decimal places).'
  }

  const selectedBranch = branches.find(
    (branch) => String(branch.id) === values.branch_id,
  )
  const capUpload = selectedBranch?.upload_capacity_mbps ?? null
  const capDownload = selectedBranch?.download_capacity_mbps ?? null
  if (capUpload !== null && upload !== null && upload > capUpload) {
    errors.upload_speed_mbps = `Exceeds branch upload backhaul (${capUpload} Mbps).`
  }
  if (capDownload !== null && download !== null && download > capDownload) {
    errors.download_speed_mbps = `Exceeds branch download backhaul (${capDownload} Mbps).`
  }
  if (values.burst_mode !== 'OFF') {
    const burstUp =
      values.burst_mode === 'CUSTOM'
        ? parseMbps(values.burst_upload_mbps)
        : upload !== null
          ? upload * Number(values.burst_mode)
          : null
    const burstDown =
      values.burst_mode === 'CUSTOM'
        ? parseMbps(values.burst_download_mbps)
        : download !== null
          ? download * Number(values.burst_mode)
          : null
    if (capUpload !== null && burstUp !== null && burstUp > capUpload) {
      errors.burst_upload_mbps = `Burst exceeds branch upload backhaul (${capUpload} Mbps).`
    }
    if (capDownload !== null && burstDown !== null && burstDown > capDownload) {
      errors.burst_download_mbps = `Burst exceeds branch download backhaul (${capDownload} Mbps).`
    }
  }

  const devices = parseWhole(values.max_devices)
  if (devices === null || devices < 1 || devices > 100) {
    errors.max_devices = 'Max devices must be between 1 and 100.'
  }

  if (values.plan_type === 'FREE_TRIAL') {
    if (!['CHARGE', 'CUT_OFF', 'RUN_DOWN'].includes(values.after_trial_policy)) {
      errors.after_trial_policy = 'Choose what happens after the trial.'
    }
    const dailyCap = parseWhole(values.trial_daily_cap)
    if (dailyCap === null || dailyCap < 1 || dailyCap > 100_000) {
      errors.trial_daily_cap = 'Daily cap must be between 1 and 100,000.'
    }
    const cooldown = parseWhole(values.trial_cooldown_hours)
    if (cooldown === null || cooldown > 8_760) {
      errors.trial_cooldown_hours = 'Cooldown must be between 0 and 8,760 hours.'
    }
  }

  const idle = optionalWhole(values.idle_timeout_minutes)
  if (idle !== null && (Number.isNaN(idle) || idle < 1)) {
    errors.idle_timeout_minutes = 'Enter idle timeout in whole minutes.'
  }

  const dataLimit = parseDataLimitGb(values.data_limit_gb)
  if (dataLimit !== null && Number.isNaN(dataLimit)) {
    errors.data_limit_gb =
      'Enter a valid GB amount (e.g. 7.5) or leave blank for unlimited.'
  }

  if (values.burst_mode !== 'OFF') {
    if (values.burst_mode === 'CUSTOM') {
      const burstUp = parseMbps(values.burst_upload_mbps)
      if (burstUp === null || burstUp <= 0) {
        errors.burst_upload_mbps =
          'Burst upload must be greater than 0 Mbps (up to 2 decimal places).'
      }
      const burstDown = parseMbps(values.burst_download_mbps)
      if (burstDown === null || burstDown <= 0) {
        errors.burst_download_mbps =
          'Burst download must be greater than 0 Mbps (up to 2 decimal places).'
      }
    }
    const threshUp = parseMbps(values.burst_threshold_upload_mbps)
    if (threshUp === null || threshUp <= 0) {
      errors.burst_threshold_upload_mbps =
        'Threshold upload must be greater than 0 Mbps (up to 2 decimal places).'
    }
    const threshDown = parseMbps(values.burst_threshold_download_mbps)
    if (threshDown === null || threshDown <= 0) {
      errors.burst_threshold_download_mbps =
        'Threshold download must be greater than 0 Mbps (up to 2 decimal places).'
    }
    const burstTime = parseWhole(values.burst_time_seconds)
    if (burstTime === null || burstTime < 1) {
      errors.burst_time_seconds = 'Burst time must be at least 1 second.'
    }
  }

  if (values.fup_enabled) {
    if (values.data_limit_gb.trim() !== '') {
      errors.data_limit_gb = 'Leave Data Limit blank to enable FUP.'
    }
    const trigger = parseWhole(values.fup_trigger_gb)
    if (trigger === null || trigger < 1) {
      errors.fup_trigger_gb = 'FUP trigger must be at least 1 GB.'
    }
    const reducedUp = parseMbps(values.fup_reduced_upload_mbps)
    if (reducedUp === null || reducedUp <= 0) {
      errors.fup_reduced_upload_mbps =
        'Reduced upload must be greater than 0 Mbps (up to 2 decimal places).'
    }
    const reducedDown = parseMbps(values.fup_reduced_download_mbps)
    if (reducedDown === null || reducedDown <= 0) {
      errors.fup_reduced_download_mbps =
        'Reduced download must be greater than 0 Mbps (up to 2 decimal places).'
    }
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
  const selectedBranch = branches.find(
    (branch) => String(branch.id) === values.branch_id,
  )
  const fieldMessages = Object.values(fieldErrors)
  const capacityMessages = fieldMessages.filter((message) =>
    message.includes('backhaul'),
  )
  const validationNotice =
    fieldMessages.length > 0 ? (
      <div role="alert" className={styles.modal.notice}>
        <p className="m-0 font-semibold">
          {capacityMessages.length > 0
            ? 'Plan speed exceeds the selected branch backhaul capacity.'
            : 'Please fix the highlighted fields.'}
        </p>
        {capacityMessages.length > 0 ? (
          <ul className="m-0 mt-1 list-disc pl-5">
            {capacityMessages.map((message, index) => (
              <li key={`${message}-${index}`}>{message}</li>
            ))}
          </ul>
        ) : null}
      </div>
    ) : null

  const setText = (field: TextField, value: string) => {
    setValues((current) => {
      const next = { ...current, [field]: value }
      if (field === 'data_limit_gb' && value.trim() !== '') {
        next.fup_enabled = false
      }
      return next
    })
    setFieldErrors((current) => {
      if (!current[field]) return current
      const next = { ...current }
      delete next[field]
      return next
    })
  }

  const handlePlanTypeChange = (planType: PlanType) => {
    setValues((current) => ({
      ...current,
      plan_type: planType,
      price:
        planType === 'FREE_TRIAL'
          ? '0'
          : current.price === '0'
            ? ''
            : current.price,
      idle_timeout_minutes:
        planType === 'FREE_TRIAL'
          ? current.idle_timeout_minutes === '15' ||
            current.idle_timeout_minutes === ''
            ? '10'
            : current.idle_timeout_minutes
          : current.idle_timeout_minutes === '10'
            ? '15'
            : current.idle_timeout_minutes,
    }))
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (isSaving) return

    const nextErrors = validate(values, branches)
    setFieldErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    const priceMinor = decimalToMinor(values.price)
    const duration = parseWhole(values.duration)
    const upload = parseMbps(values.upload_speed_mbps)
    const download = parseMbps(values.download_speed_mbps)
    const devices = parseWhole(values.max_devices)
    const idle = optionalWhole(values.idle_timeout_minutes)
    const dataLimit = parseDataLimitGb(values.data_limit_gb)
    const burstEnabled = values.burst_mode !== 'OFF'

    let burstMultiplier: number | null = null
    let burstUpload: number | null = null
    let burstDownload: number | null = null
    let burstThresholdUp: number | null = null
    let burstThresholdDown: number | null = null
    let burstTime: number | null = null
    if (burstEnabled) {
      if (values.burst_mode === 'CUSTOM') {
        burstUpload = parseMbps(values.burst_upload_mbps)
        burstDownload = parseMbps(values.burst_download_mbps)
      } else {
        burstMultiplier = Number(values.burst_mode)
        burstUpload = upload !== null ? upload * burstMultiplier : null
        burstDownload =
          download !== null ? download * burstMultiplier : null
      }
      burstThresholdUp = parseMbps(values.burst_threshold_upload_mbps)
      burstThresholdDown = parseMbps(
        values.burst_threshold_download_mbps,
      )
      burstTime = parseWhole(values.burst_time_seconds)
    }

    const fupTrigger = values.fup_enabled
      ? parseWhole(values.fup_trigger_gb)
      : null
    const fupUpload = values.fup_enabled
      ? parseMbps(values.fup_reduced_upload_mbps)
      : null
    const fupDownload = values.fup_enabled
      ? parseMbps(values.fup_reduced_download_mbps)
      : null
    const trialDailyCap = parseWhole(values.trial_daily_cap)
    const trialCooldownHours = parseWhole(values.trial_cooldown_hours)

    if (
      priceMinor === null ||
      duration === null ||
      upload === null ||
      download === null ||
      devices === null ||
      Number.isNaN(idle) ||
      Number.isNaN(dataLimit) ||
      (burstEnabled &&
        (burstUpload === null ||
          burstDownload === null ||
          burstThresholdUp === null ||
          burstThresholdDown === null ||
          burstTime === null)) ||
      (values.fup_enabled &&
        (fupTrigger === null ||
          fupUpload === null ||
          fupDownload === null))
    ) {
      return
    }

    onSubmit({
      branch_id: Number(values.branch_id),
      name: values.name.trim(),
      price_minor: values.plan_type === 'FREE_TRIAL' ? 0 : priceMinor,
      billing_cycle: values.billing_cycle,
      duration,
      upload_speed_mbps: upload,
      download_speed_mbps: download,
      max_devices: devices,
      is_active: values.is_active,
      plan_type: values.plan_type,
      after_trial_policy: values.after_trial_policy,
      trial_daily_cap: trialDailyCap ?? 50,
      trial_cooldown_hours: trialCooldownHours ?? 24,
      idle_timeout_minutes: idle,
      data_limit_gb: dataLimit,
      burst_enabled: burstEnabled,
      burst_multiplier: burstMultiplier,
      burst_upload_mbps: burstUpload,
      burst_download_mbps: burstDownload,
      burst_threshold_upload_mbps: burstThresholdUp,
      burst_threshold_download_mbps: burstThresholdDown,
      burst_time_seconds: burstTime,
      fup_enabled: values.fup_enabled,
      fup_trigger_gb: fupTrigger,
      fup_reduced_upload_mbps: fupUpload,
      fup_reduced_download_mbps: fupDownload,
    })
  }

  const baseUpload = parseMbps(values.upload_speed_mbps)
  const baseDownload = parseMbps(values.download_speed_mbps)
  const burstMultiplierValue =
    values.burst_mode !== 'OFF' && values.burst_mode !== 'CUSTOM'
      ? Number(values.burst_mode)
      : null
  const burstPreviewUp =
    baseUpload !== null && burstMultiplierValue !== null
      ? baseUpload * burstMultiplierValue
      : null
  const burstPreviewDown =
    baseDownload !== null && burstMultiplierValue !== null
      ? baseDownload * burstMultiplierValue
      : null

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
        ) : (
          validationNotice
        )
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
          {selectedBranch &&
          (selectedBranch.upload_capacity_mbps !== null ||
            selectedBranch.download_capacity_mbps !== null) ? (
            <p className="m-0 text-xs text-[var(--muted)]">
              Branch backhaul: {selectedBranch.upload_capacity_mbps ?? '?'} Mbps
              up / {selectedBranch.download_capacity_mbps ?? '?'} Mbps down.
              Plans exceeding the link are blocked.
            </p>
          ) : null}
        </div>

        <div className="grid gap-1.5 sm:col-span-2">
          <label className={styles.form.label} htmlFor="plan-type">
            Plan Type
          </label>
          <select
            id="plan-type"
            className={FIELD_CLASS}
            value={values.plan_type}
            disabled={isSaving}
            onChange={(event) =>
              handlePlanTypeChange(event.target.value as PlanType)
            }
          >
            <option value="PAID">Paid</option>
            <option value="FREE_TRIAL">Free Trial</option>
          </select>
          <p className="m-0 text-xs text-[var(--muted)]">
            Free trials default to GHS 0.00 and can be claimed once per phone/MAC
            after SMS OTP verification.
          </p>
        </div>

        {values.plan_type === 'FREE_TRIAL' ? (
          <div className="grid gap-3 rounded-lg bg-[var(--bg-soft)] p-3.5 sm:col-span-2 sm:grid-cols-3">
            <div className="grid gap-1.5">
              <label className={styles.form.label} htmlFor="plan-trial-policy">
                After Trial
              </label>
              <select
                id="plan-trial-policy"
                className={FIELD_CLASS}
                value={values.after_trial_policy}
                disabled={isSaving}
                onChange={(event) =>
                  setValues((current) => ({
                    ...current,
                    after_trial_policy: event.target.value as TrialPolicy,
                  }))
                }
              >
                <option value="CUT_OFF">Cut off</option>
                <option value="RUN_DOWN">Run down</option>
                <option value="CHARGE">Charge (pending payment)</option>
              </select>
            </div>
            <div className="grid gap-1.5">
              <label className={styles.form.label} htmlFor="plan-trial-cap">
                Daily Trial Cap
              </label>
              <input
                id="plan-trial-cap"
                className={FIELD_CLASS}
                value={values.trial_daily_cap}
                inputMode="numeric"
                disabled={isSaving}
                aria-invalid={Boolean(fieldErrors.trial_daily_cap)}
                onChange={(event) =>
                  setValues((current) => ({
                    ...current,
                    trial_daily_cap: event.target.value,
                  }))
                }
              />
              <FieldError
                message={fieldErrors.trial_daily_cap}
                id="plan-trial-cap-error"
              />
            </div>
            <div className="grid gap-1.5">
              <label className={styles.form.label} htmlFor="plan-trial-cooldown">
                Cooldown (Hours)
              </label>
              <input
                id="plan-trial-cooldown"
                className={FIELD_CLASS}
                value={values.trial_cooldown_hours}
                inputMode="numeric"
                disabled={isSaving}
                aria-invalid={Boolean(fieldErrors.trial_cooldown_hours)}
                onChange={(event) =>
                  setValues((current) => ({
                    ...current,
                    trial_cooldown_hours: event.target.value,
                  }))
                }
              />
              <FieldError
                message={fieldErrors.trial_cooldown_hours}
                id="plan-trial-cooldown-error"
              />
            </div>
          </div>
        ) : null}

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
            disabled={isSaving || values.plan_type === 'FREE_TRIAL'}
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
          <label className={styles.form.label} htmlFor="plan-idle">
            Idle Timeout (Minutes)
          </label>
          <input
            id="plan-idle"
            className={FIELD_CLASS}
            value={values.idle_timeout_minutes}
            inputMode="numeric"
            placeholder="10 for Free Trial, 15 for Paid"
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.idle_timeout_minutes)}
            aria-describedby={
              fieldErrors.idle_timeout_minutes
                ? 'plan-idle-error'
                : undefined
            }
            onChange={(event) =>
              setText('idle_timeout_minutes', event.target.value)
            }
          />
          <FieldError
            message={fieldErrors.idle_timeout_minutes}
            id="plan-idle-error"
          />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="plan-data-limit">
            Data Limit (GB)
          </label>
          <input
            id="plan-data-limit"
            className={FIELD_CLASS}
            value={values.data_limit_gb}
            inputMode="decimal"
            step="any"
            placeholder="Unlimited"
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.data_limit_gb)}
            aria-describedby={
              fieldErrors.data_limit_gb ? 'plan-data-limit-error' : undefined
            }
            onChange={(event) => setText('data_limit_gb', event.target.value)}
          />
          <FieldError
            message={fieldErrors.data_limit_gb}
            id="plan-data-limit-error"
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
            inputMode="decimal"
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
            inputMode="decimal"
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

        <div className="grid gap-3 p-3.5 sm:col-span-2 sm:grid-cols-2">
          <div className="grid gap-1 sm:col-span-2">
            <h3 className={`${styles.modal.title} !text-[20px]`}>
              Speed Burst (Mbps)
            </h3>
            <p className="m-0 text-xs text-[var(--muted)]">
              Presets multiply the base speeds (e.g. 5 Mbps at 2x = 10 Mbps).
            </p>
          </div>

          <div className="grid gap-1.5">
            <label className={styles.form.label} htmlFor="plan-burst-mode">
              Burst Mode
            </label>
            <select
              id="plan-burst-mode"
              className={FIELD_CLASS}
              value={values.burst_mode}
              disabled={isSaving}
              onChange={(event) =>
                setValues((current) => ({
                  ...current,
                  burst_mode: event.target.value as BurstMode,
                }))
              }
            >
              <option value="OFF">Off</option>
              <option value="2">2x</option>
              <option value="3">3x</option>
              <option value="5">5x</option>
              <option value="10">10x</option>
              <option value="CUSTOM">Custom</option>
            </select>
          </div>

          {values.burst_mode !== 'OFF' &&
          values.burst_mode !== 'CUSTOM' ? (
            <div className="grid gap-1.5 content-start">
              <span className={styles.form.label}>Calculated Burst</span>
              <p className="m-0 text-sm font-semibold text-[var(--main-dark)]">
                {burstPreviewUp ?? '—'} Mbps ↑ / {burstPreviewDown ?? '—'} Mbps ↓
              </p>
            </div>
          ) : null}

          {values.burst_mode === 'CUSTOM' ? (
            <>
              <div className="grid gap-1.5">
                <label className={styles.form.label} htmlFor="plan-burst-upload">
                  Burst Upload (Mbps)
                </label>
                <input
                  id="plan-burst-upload"
                  className={FIELD_CLASS}
                  value={values.burst_upload_mbps}
                  inputMode="decimal"
                  disabled={isSaving}
                  aria-invalid={Boolean(fieldErrors.burst_upload_mbps)}
                  onChange={(event) =>
                    setText('burst_upload_mbps', event.target.value)
                  }
                />
                <FieldError
                  message={fieldErrors.burst_upload_mbps}
                  id="plan-burst-upload-error"
                />
              </div>
              <div className="grid gap-1.5">
                <label className={styles.form.label} htmlFor="plan-burst-download">
                  Burst Download (Mbps)
                </label>
                <input
                  id="plan-burst-download"
                  className={FIELD_CLASS}
                  value={values.burst_download_mbps}
                  inputMode="decimal"
                  disabled={isSaving}
                  aria-invalid={Boolean(fieldErrors.burst_download_mbps)}
                  onChange={(event) =>
                    setText('burst_download_mbps', event.target.value)
                  }
                />
                <FieldError
                  message={fieldErrors.burst_download_mbps}
                  id="plan-burst-download-error"
                />
              </div>
            </>
          ) : null}

          {values.burst_mode !== 'OFF' ? (
            <>
              <div className="grid gap-1.5">
                <label className={styles.form.label} htmlFor="plan-burst-threshold-up">
                  Burst Threshold Up (Mbps)
                </label>
                <input
                  id="plan-burst-threshold-up"
                  className={FIELD_CLASS}
                  value={values.burst_threshold_upload_mbps}
                  inputMode="decimal"
                  disabled={isSaving}
                  aria-invalid={Boolean(fieldErrors.burst_threshold_upload_mbps)}
                  onChange={(event) =>
                    setText('burst_threshold_upload_mbps', event.target.value)
                  }
                />
                <FieldError
                  message={fieldErrors.burst_threshold_upload_mbps}
                  id="plan-burst-threshold-up-error"
                />
              </div>
              <div className="grid gap-1.5">
                <label className={styles.form.label} htmlFor="plan-burst-threshold-down">
                  Burst Threshold Down (Mbps)
                </label>
                <input
                  id="plan-burst-threshold-down"
                  className={FIELD_CLASS}
                  value={values.burst_threshold_download_mbps}
                  inputMode="decimal"
                  disabled={isSaving}
                  aria-invalid={Boolean(
                    fieldErrors.burst_threshold_download_mbps,
                  )}
                  onChange={(event) =>
                    setText(
                      'burst_threshold_download_mbps',
                      event.target.value,
                    )
                  }
                />
                <FieldError
                  message={fieldErrors.burst_threshold_download_mbps}
                  id="plan-burst-threshold-down-error"
                />
              </div>
              <div className="grid gap-1.5">
                <label className={styles.form.label} htmlFor="plan-burst-time">
                  Burst Time (Seconds)
                </label>
                <input
                  id="plan-burst-time"
                  className={FIELD_CLASS}
                  value={values.burst_time_seconds}
                  inputMode="numeric"
                  disabled={isSaving}
                  aria-invalid={Boolean(fieldErrors.burst_time_seconds)}
                  onChange={(event) =>
                    setText('burst_time_seconds', event.target.value)
                  }
                />
                <FieldError
                  message={fieldErrors.burst_time_seconds}
                  id="plan-burst-time-error"
                />
              </div>
            </>
          ) : null}
        </div>

        <div
          className={`grid gap-3 -[var(--text)] p-3.5 sm:col-span-2 ${
            values.data_limit_gb.trim() !== '' ? 'opacity-60' : ''
          }`}
        >
          <label className="flex items-start gap-3">
            <input
              type="checkbox"
              checked={values.fup_enabled}
              disabled={
                isSaving || values.data_limit_gb.trim() !== ''
              }
              className="mt-0.5 h-4 w-4 accent-[var(--accent)]"
              onChange={(event) =>
                setValues((current) => ({
                  ...current,
                  fup_enabled: event.target.checked,
                }))
              }
            />
            <span>
              <span className="block text-sm font-semibold text-[var(--main-dark)]">
                Enable FUP Throttle
              </span>
              <span className="block text-xs text-[var(--muted)]">
                Only available when Data Limit is blank/unlimited. When usage
                crosses the trigger, active sessions are throttled via CoA.
              </span>
            </span>
          </label>
          {values.fup_enabled ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="grid gap-1.5">
                <label className={styles.form.label} htmlFor="plan-fup-trigger">
                  FUP Trigger (GB)
                </label>
                <input
                  id="plan-fup-trigger"
                  className={FIELD_CLASS}
                  value={values.fup_trigger_gb}
                  inputMode="numeric"
                  disabled={isSaving}
                  aria-invalid={Boolean(fieldErrors.fup_trigger_gb)}
                  onChange={(event) =>
                    setText('fup_trigger_gb', event.target.value)
                  }
                />
                <FieldError
                  message={fieldErrors.fup_trigger_gb}
                  id="plan-fup-trigger-error"
                />
              </div>
              <div className="grid gap-1.5">
                <label className={styles.form.label} htmlFor="plan-fup-upload">
                  FUP Reduced Upload (Mbps)
                </label>
                <input
                  id="plan-fup-upload"
                  className={FIELD_CLASS}
                  value={values.fup_reduced_upload_mbps}
                  inputMode="decimal"
                  disabled={isSaving}
                  aria-invalid={Boolean(
                    fieldErrors.fup_reduced_upload_mbps,
                  )}
                  onChange={(event) =>
                    setText('fup_reduced_upload_mbps', event.target.value)
                  }
                />
                <FieldError
                  message={fieldErrors.fup_reduced_upload_mbps}
                  id="plan-fup-upload-error"
                />
              </div>
              <div className="grid gap-1.5">
                <label className={styles.form.label} htmlFor="plan-fup-download">
                  FUP Reduced Download (Mbps)
                </label>
                <input
                  id="plan-fup-download"
                  className={FIELD_CLASS}
                  value={values.fup_reduced_download_mbps}
                  inputMode="decimal"
                  disabled={isSaving}
                  aria-invalid={Boolean(
                    fieldErrors.fup_reduced_download_mbps,
                  )}
                  onChange={(event) =>
                    setText('fup_reduced_download_mbps', event.target.value)
                  }
                />
                <FieldError
                  message={fieldErrors.fup_reduced_download_mbps}
                  id="plan-fup-download-error"
                />
              </div>
            </div>
          ) : null}
        </div>

        <label className="flex items-start gap-3  px-3.5 py-3 sm:col-span-2">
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
