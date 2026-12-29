import { useEffect, useMemo, useState, type FormEvent } from 'react'

import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import type { SwitchRequiredInfo } from '@/vouchers/service/publicVoucherService'

const DARK_INPUT =
  'min-w-0 flex-1 rounded-xl border-0 bg-black/40 px-3 py-4 font-mono text-sm text-white placeholder:text-white/35 focus:border-white/70 focus:outline-none w-full'

const DARK_BUTTON =
  'inline-flex w-full items-center justify-center rounded-xl px-6 py-4 text-xs font-bold uppercase tracking-[0.08em] text-white disabled:cursor-not-allowed disabled:opacity-50'

const VOUCHER_HEAD_LENGTH = 8
const VOUCHER_LENGTH = 13

function formatVoucherCode(raw: string): string {
  const cleaned = raw
    .replace(/[^a-zA-Z0-9]/g, '')
    .toUpperCase()
    .slice(0, VOUCHER_LENGTH)

  const head = cleaned.slice(0, VOUCHER_HEAD_LENGTH)
  const tail = cleaned.slice(VOUCHER_HEAD_LENGTH)
  const groups: string[] = head.match(/.{1,4}/g) ?? []
  if (tail) groups.push(tail)
  return groups.join('-')
}

const SWITCH_SECRET_LENGTH = 8

function formatSwitchSecret(raw: string): string {
  return raw.replace(/[^a-zA-Z0-9]/g, '').toUpperCase().slice(0, SWITCH_SECRET_LENGTH)
}

interface VoucherSwitchCardProps {
  portalToken?: string | null
  info: SwitchRequiredInfo | null
  isSwitching?: boolean
  error?: string | null
  onSwitch: (voucherCode: string, switchSecret: string) => void
  onClose: () => void
}

/**
 * Explicit secure device-switch confirmation.
 *
 * Rendered only inside the branch portal when a signed portal token exists.
 * The voucher code input is always a fresh, empty field - the full code from
 * the original redemption card is never prefilled, displayed, or echoed.
 */
export function VoucherSwitchCard({
  portalToken = null,
  info,
  isSwitching = false,
  error = null,
  onSwitch,
  onClose,
}: VoucherSwitchCardProps) {
  const [code, setCode] = useState('')
  const [secret, setSecret] = useState('')
  const formatted = useMemo(() => formatVoucherCode(code), [code])
  const cleaned = formatted.replace(/-/g, '')
  const isComplete = cleaned.length === VOUCHER_LENGTH
  const isSecretComplete = secret.length === SWITCH_SECRET_LENGTH

  useEffect(() => {
    setCode('')
    setSecret('')
  }, [info?.code, info?.activeDevices, info?.maxDevices])

  if (!portalToken || !info) return null

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!isComplete || !isSecretComplete || isSwitching) return
    onSwitch(cleaned, secret)
  }

  return (
    <ModelBase
      open
      title="Voucher is in use"
      description="This voucher is currently in use on another device. Enter the full voucher code and the Switch Secret from your voucher SMS or receipt to claim this session and switch to this device."
      titleId="voucher-switch-title"
      onClose={onClose}
      isBusy={isSwitching}
      panelClassName="max-w-md"
      variant="dark"
      notice={
        error ? (
          <p role="alert" className={styles.form.notice}>
            {error}
          </p>
        ) : null
      }
    >
      <form className="grid gap-4" onSubmit={handleSubmit} noValidate>
        <label
          className={`grid gap-1.5 !text-white/75 ${styles.form.label}`}
          htmlFor="switch-voucher-code"
        >
          Full voucher code
          <input
            id="switch-voucher-code"
            type="text"
            inputMode="text"
            autoComplete="off"
            spellCheck={false}
            maxLength={16}
            placeholder="____-____-_____"
            value={formatted}
            onChange={(event) => setCode(event.target.value)}
            className={`${DARK_INPUT} text-center uppercase tracking-[0.18em]`}
            disabled={isSwitching}
          />
        </label>

        <label
          className={`grid gap-1.5 !text-white/75 ${styles.form.label}`}
          htmlFor="switch-secret"
        >
          Switch Secret
          <input
            id="switch-secret"
            type="text"
            inputMode="text"
            autoComplete="off"
            spellCheck={false}
            maxLength={SWITCH_SECRET_LENGTH}
            placeholder="SWITCH SECRET"
            value={secret}
            onChange={(event) => setSecret(formatSwitchSecret(event.target.value))}
            className={`${DARK_INPUT} text-center uppercase tracking-[0.18em]`}
            disabled={isSwitching}
          />
        </label>

        <button
          type="submit"
          className={`${DARK_BUTTON} ${styles.bg.glass}`}
          disabled={!isComplete || !isSecretComplete || isSwitching}
          aria-busy={isSwitching}
        >
          {isSwitching ? 'Switching...' : 'Claim Session / Switch Device'}
        </button>

        {isSwitching ? (
          <p role="status" className={`m-0 !text-white/70 ${styles.text.hint}`}>
            Switching to this device...
          </p>
        ) : null}
      </form>
    </ModelBase>
  )
}
