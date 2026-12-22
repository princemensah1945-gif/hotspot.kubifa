import { useEffect, useState, type FormEvent } from 'react'

import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import {
  formatDuration,
  formatPrice,
  type Plan,
} from '@/plans/service/planService'
import type { GenerateBatchInput } from '@/vouchers/service/voucherService'

const CANONICAL_FORMAT = 'XXXX-XXXX-XXXXX'

interface FormValues {
  plan_id: string
  batch_name: string
  quantity: string
}

const EMPTY_VALUES: FormValues = {
  plan_id: '',
  batch_name: '',
  quantity: '50',
}

function validate(values: FormValues): Record<string, string> {
  const errors: Record<string, string> = {}
  if (!values.plan_id) errors.plan_id = 'Choose a plan.'

  if (values.batch_name.trim().length > 128) {
    errors.batch_name = 'Batch name must be at most 128 characters.'
  }

  const quantity = Number(values.quantity.trim())
  if (!Number.isInteger(quantity) || quantity < 1 || quantity > 5000) {
    errors.quantity = 'Quantity must be a whole number between 1 and 5000.'
  }

  return errors
}

interface VoucherFormModalProps {
  open: boolean
  plans: Plan[]
  isGenerating: boolean
  error: string | null
  onClose: () => void
  onSubmit: (input: GenerateBatchInput) => void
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

export function VoucherFormModal({
  open,
  plans,
  isGenerating,
  error,
  onClose,
  onSubmit,
}: VoucherFormModalProps) {
  const [values, setValues] = useState<FormValues>(EMPTY_VALUES)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  useEffect(() => {
    if (!open) return
    setValues(EMPTY_VALUES)
    setFieldErrors({})
  }, [open])

  if (!open) return null

  const setText = (field: keyof FormValues, value: string) => {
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
    if (isGenerating) return

    const nextErrors = validate(values)
    setFieldErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    const batchName = values.batch_name.trim()
    onSubmit({
      plan_id: Number(values.plan_id),
      quantity: Number(values.quantity.trim()),
      ...(batchName ? { batch_name: batchName } : {}),
    })
  }

  return (
    <ModelBase
      open={open}
      title="Generate Batch"
      description="Each voucher snapshots the plan's duration and speed limits at generation time."
      titleId="voucher-form-title"
      onClose={onClose}
      isBusy={isGenerating}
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
          <label className={styles.form.label} htmlFor="voucher-plan">
            Target Plan
          </label>
          <select
            id="voucher-plan"
            className={FIELD_CLASS}
            value={values.plan_id}
            disabled={isGenerating || plans.length === 0}
            aria-invalid={Boolean(fieldErrors.plan_id)}
            aria-describedby={
              fieldErrors.plan_id ? 'voucher-plan-error' : undefined
            }
            onChange={(event) => setText('plan_id', event.target.value)}
          >
            <option value="">Select an active plan…</option>
            {plans.map((plan) => (
              <option key={plan.id} value={plan.id}>
                {plan.name} · {formatPrice(plan)} · {formatDuration(plan)}
              </option>
            ))}
          </select>
          {plans.length === 0 ? (
            <p className="m-0 text-xs text-[var(--muted)]">
              No active plans. Create or enable a plan first.
            </p>
          ) : null}
          <FieldError message={fieldErrors.plan_id} id="voucher-plan-error" />
        </div>

        <div className="grid gap-1.5 sm:col-span-2">
          <label className={styles.form.label} htmlFor="voucher-batch-name">
            Batch Name <span className="font-normal normal-case">(optional)</span>
          </label>
          <input
            id="voucher-batch-name"
            className={FIELD_CLASS}
            value={values.batch_name}
            placeholder="e.g. Black Friday Batch"
            disabled={isGenerating}
            onChange={(event) => setText('batch_name', event.target.value)}
          />
          <FieldError
            message={fieldErrors.batch_name}
            id="voucher-batch-name-error"
          />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="voucher-quantity">
            Quantity
          </label>
          <input
            id="voucher-quantity"
            className={FIELD_CLASS}
            value={values.quantity}
            inputMode="numeric"
            disabled={isGenerating}
            aria-invalid={Boolean(fieldErrors.quantity)}
            aria-describedby={
              fieldErrors.quantity ? 'voucher-quantity-error' : undefined
            }
            onChange={(event) => setText('quantity', event.target.value)}
          />
          <FieldError
            message={fieldErrors.quantity}
            id="voucher-quantity-error"
          />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="voucher-code-format">
            Code Format
          </label>
          <input
            id="voucher-code-format"
            className={`${FIELD_CLASS} font-mono`}
            value={CANONICAL_FORMAT}
            readOnly
            disabled
          />
          <p className="m-0 text-xs text-[var(--muted)]">
            13-character public code. Each voucher gets its own long RADIUS
            username and password when activated.
          </p>
        </div>

        <div className="mt-2 flex flex-col-reverse gap-2 sm:col-span-2 sm:flex-row sm:justify-end">
          <button
            type="button"
            onClick={onClose}
            disabled={isGenerating}
            className={styles.button.secondary}
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isGenerating}
            className={styles.button.primarySmall}
          >
            {isGenerating ? 'Generating…' : 'Generate batch'}
          </button>
        </div>
      </form>
    </ModelBase>
  )
}
