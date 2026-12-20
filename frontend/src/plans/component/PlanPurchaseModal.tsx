/**
 * Buy dialog for the public branch portal.
 *
 * Collects the Mobile Money number that will pay, then lets the page start the
 * ExpressPay checkout. The number matters: it is stored on the ledger row and
 * is the only address the voucher SMS is sent to, because ExpressPay does not
 * echo the payer's number back on the webhook.
 */

import { useState, type FormEvent } from 'react'

import { ModelBase } from '@/core/ui/model_base'
import { styles } from '@/core/global_theme/styles'
import { formatPrice, type PublicPlan } from '@/plans/service/publicPlanService'

/** 0XXXXXXXXX, 233XXXXXXXXX or +233XXXXXXXXX. */
const GHANA_MOBILE = /^(?:0\d{9}|233\d{9})$/

/**
 * `024 412 3456`, `+233 24 412 3456`, `233244123456` -> `0244123456`.
 *
 * Returns null when the number cannot be a Ghana mobile line, so the Pay
 * button never sends a value that the SMS provider or ExpressPay would reject.
 */
export function normaliseMobileMoney(raw: string): string | null {
  const cleaned = raw.replace(/[\s()+-]/g, '')
  if (!GHANA_MOBILE.test(cleaned)) return null
  return cleaned.startsWith('233') ? `0${cleaned.slice(3)}` : cleaned
}

export interface PlanPurchaseModalProps {
  /** Null keeps the dialog closed. */
  plan: PublicPlan | null
  isBusy: boolean
  error: string | null
  onClose: () => void
  onPay: (phone: string) => void
}

export function PlanPurchaseModal({
  plan,
  isBusy,
  error,
  onClose,
  onPay,
}: PlanPurchaseModalProps) {
  const [phone, setPhone] = useState('')
  const [showValidation, setShowValidation] = useState(false)

  if (!plan) return null

  const normalised = normaliseMobileMoney(phone)
  const isInvalid = showValidation && normalised === null

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setShowValidation(true)
    if (normalised === null || isBusy) return
    onPay(normalised)
  }

  return (
    <ModelBase
      open
      title={`Buy ${plan.name}`}
      description={`${formatPrice(plan.price_minor, plan.currency)} - paid with Mobile Money.`}
      titleId="plan-purchase-title"
      onClose={onClose}
      isBusy={isBusy}
      panelClassName="max-w-md"
      notice={
        error ? (
          <p role="alert" className={styles.form.notice}>
            {error}
          </p>
        ) : null
      }
    >
      <form className="grid gap-4" onSubmit={handleSubmit} noValidate>
        <label className={`grid gap-1.5 ${styles.form.label}`} htmlFor="momo-number">
          Mobile Money number
          <input
            id="momo-number"
            type="tel"
            inputMode="tel"
            autoComplete="tel"
            autoFocus
            placeholder="024 412 3456"
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
            aria-invalid={isInvalid}
            aria-describedby="momo-help"
            className={`${styles.form.input} font-mono`}
            disabled={isBusy}
          />
        </label>

        <p
          id="momo-help"
          role={isInvalid ? 'alert' : undefined}
          className={`m-0 ${styles.text.hint} ${isInvalid ? 'text-[var(--danger)]' : ''}`}
        >
          {isInvalid
            ? 'Enter the number that will pay, e.g. 0244123456.'
            : 'The voucher code is sent to this number by SMS once the payment succeeds.'}
        </p>

        <button type="submit" className={styles.button.primary} disabled={isBusy}>
          {isBusy
            ? 'Starting payment...'
            : `Pay ${formatPrice(plan.price_minor, plan.currency)}`}
        </button>
      </form>
    </ModelBase>
  )
}
