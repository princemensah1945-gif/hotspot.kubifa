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
  claimedVoucherCode?: string | null
  /** True while the claimed voucher is auto-connecting the device. */
  isConnecting?: boolean
  connectError?: string | null
  /** Called when the customer taps OK on the claimed voucher. */
  onConnect?: () => void
  onClose: () => void
  onPay: (phone: string) => void
  onRequestOtp?: (phone: string) => Promise<void>
  onVerifyOtp?: (phone: string, code: string) => Promise<void>
}

export function PlanPurchaseModal({
  plan,
  isBusy,
  error,
  claimedVoucherCode,
  isConnecting = false,
  connectError = null,
  onConnect,
  onClose,
  onPay,
  onRequestOtp,
  onVerifyOtp,
}: PlanPurchaseModalProps) {
  const [phone, setPhone] = useState('')
  const [showValidation, setShowValidation] = useState(false)
  const [otpSent, setOtpSent] = useState(false)
  const [otpCode, setOtpCode] = useState('')
  const [otpError, setOtpError] = useState<string | null>(null)
  const [otpBusy, setOtpBusy] = useState(false)
  const [copied, setCopied] = useState(false)

  if (!plan) return null

  const isFreeTrial = plan.plan_type === 'FREE_TRIAL'
  const normalised = normaliseMobileMoney(phone)
  const isInvalid = showValidation && normalised === null
  const busy = isBusy || otpBusy

  async function sendOtp() {
    if (normalised === null || !onRequestOtp || busy) return
    setOtpBusy(true)
    setOtpError(null)
    try {
      await onRequestOtp(normalised)
      setOtpSent(true)
    } catch (cause) {
      setOtpError(cause instanceof Error ? cause.message : 'Could not send the code.')
    } finally {
      setOtpBusy(false)
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setShowValidation(true)
    if (normalised === null || busy) return
    if (!isFreeTrial) {
      onPay(normalised)
      return
    }
    if (!otpSent) {
      await sendOtp()
      return
    }
    if (!otpCode.trim() || !onVerifyOtp) {
      setOtpError('Enter the verification code we sent by SMS.')
      return
    }
    setOtpBusy(true)
    setOtpError(null)
    try {
      await onVerifyOtp(normalised, otpCode.trim())
      onPay(normalised)
    } catch (cause) {
      setOtpError(cause instanceof Error ? cause.message : 'Invalid verification code.')
    } finally {
      setOtpBusy(false)
    }
  }

  async function copyCode() {
    if (!claimedVoucherCode) return
    try {
      await navigator.clipboard.writeText(claimedVoucherCode)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      setCopied(false)
    }
  }

  const darkPanelButton =
    'inline-flex w-full items-center justify-center rounded-xl px-6 py-4 text-xs font-bold uppercase tracking-[0.08em] text-white disabled:cursor-not-allowed disabled:opacity-50'
  const darkInput =
    'min-w-0 flex-1 rounded-xl border-0 bg-black/40 px-3 py-4 font-mono text-sm text-white placeholder:text-white/35 focus:border-white/70 focus:outline-none'

  if (claimedVoucherCode) {
    return (
      <ModelBase
        open
        title={`${plan.name} claimed`}
        description="Your free trial voucher is ready."
        titleId="plan-purchase-title"
        onClose={onClose}
        isBusy={isConnecting}
        panelClassName="max-w-md"
        variant="dark"
      >
        <div className="grid gap-4">
          <div className="grid gap-1.5">
            <p className="m-0 text-sm text-white/70">Voucher code</p>
            <p className="m-0 break-all rounded-lg bg-black/40 p-3 text-center font-mono text-lg font-bold text-white">
              {claimedVoucherCode}
            </p>
            <button
              type="button"
              className={`${darkPanelButton} ${styles.bg.glass}`}
              onClick={copyCode}
              disabled={isConnecting}
            >
              {copied ? 'Copied' : 'Copy code'}
            </button>
          </div>

          <p className={`m-0 !text-white/70 ${styles.text.hint}`}>
            Copy and save this code somewhere safe. If you disconnect and need
            to get back online, type this code on the portal.
          </p>

          {connectError ? (
            <p role="alert" className={styles.form.notice}>
              {connectError}
            </p>
          ) : null}

          <button
            type="button"
            className={`${darkPanelButton} ${styles.bg.glass}`}
            onClick={onConnect}
            disabled={isConnecting}
          >
            {isConnecting ? 'Connecting...' : 'OK, Connect Me'}
          </button>
        </div>
      </ModelBase>
    )
  }

  return (
    <ModelBase
      open
      title={isFreeTrial ? `Claim ${plan.name}` : `Buy ${plan.name}`}
      description={
        isFreeTrial
          ? 'Free Trial - enter your phone to claim once per phone/device.'
          : `${formatPrice(plan.price_minor, plan.currency)} - paid with Mobile Money.`
      }
      titleId="plan-purchase-title"
      onClose={onClose}
      isBusy={isBusy}
      panelClassName="max-w-md"
      variant="dark"
      notice={
        error || otpError ? (
          <p role="alert" className={styles.form.notice}>
            {error || otpError}
          </p>
        ) : null
      }
    >
      <form className="grid gap-4" onSubmit={handleSubmit} noValidate>
        <label
          className={`grid gap-1.5 !text-white/75 ${styles.form.label}`}
          htmlFor="momo-number"
        >
          {isFreeTrial ? 'Phone number' : 'Mobile Money number'}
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
            className={`${darkInput} w-full`}
            disabled={busy}
          />
        </label>

        {isFreeTrial && otpSent ? (
          <label
            className={`grid gap-1.5 !text-white/75 ${styles.form.label}`}
            htmlFor="trial-otp"
          >
            Verification code
            <input
              id="trial-otp"
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              placeholder="6-digit code"
              value={otpCode}
              onChange={(event) => setOtpCode(event.target.value)}
              className={`${darkInput} w-full tracking-[0.3em]`}
              disabled={busy}
            />
          </label>
        ) : null}

        <p
          id="momo-help"
          role={isInvalid ? 'alert' : undefined}
          className={`m-0 ${
            isInvalid ? 'text-[var(--danger)]' : '!text-white/70'
          } ${styles.text.hint}`}
        >
          {isInvalid
            ? 'Enter a valid Ghana mobile number, e.g. 0244123456.'
            : isFreeTrial
              ? 'Used to enforce one free trial per phone and device.'
              : 'The voucher code is sent to this number by SMS once the payment succeeds.'}
        </p>

        <button
          type="submit"
          className={`${darkPanelButton} ${styles.bg.glass}`}
          disabled={busy}
        >
          {busy
            ? isFreeTrial
              ? 'Please wait...'
              : 'Starting payment...'
            : isFreeTrial
              ? otpSent
                ? 'Verify & Claim Free Trial'
                : 'Send Verification Code'
              : `Pay ${formatPrice(plan.price_minor, plan.currency)}`}
        </button>
      </form>
    </ModelBase>
  )
}
