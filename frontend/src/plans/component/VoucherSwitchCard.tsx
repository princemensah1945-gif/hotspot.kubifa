import { useEffect, useMemo, useState, type FormEvent } from 'react'

import { styles } from '@/core/global_theme/styles'
import type { SwitchRequiredInfo } from '@/vouchers/service/publicVoucherService'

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

interface VoucherSwitchCardProps {
  portalToken?: string | null
  info: SwitchRequiredInfo | null
  isSwitching?: boolean
  error?: string | null
  onSwitch: (voucherCode: string) => void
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
}: VoucherSwitchCardProps) {
  const [code, setCode] = useState('')
  const formatted = useMemo(() => formatVoucherCode(code), [code])
  const cleaned = formatted.replace(/-/g, '')
  const isComplete = cleaned.length === VOUCHER_LENGTH

  useEffect(() => {
    setCode('')
  }, [info?.code, info?.activeDevices, info?.maxDevices])

  if (!portalToken || !info) return null

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!isComplete || isSwitching) return
    onSwitch(cleaned)
  }

  return (
    <article
      className="bg-[var(--bg-soft)] p-2 md:p-5 space-y-2 md:space-y-0 rounded-xl"
      aria-labelledby="voucher-switch-heading"
    >
      <h2
        id="voucher-switch-heading"
        className={`mb-0 !text-[var(--main-dark)] ${styles.text.h4}`}
      >
        This voucher is currently in use on another device.
      </h2>
      <p className={`m-0 mt-1 ${styles.text.hint}`}>
        {'Enter the full voucher code to claim this session and switch to this device.'}
      </p>

      {error ? (
        <p role="alert" className={styles.form.notice}>
          {error}
        </p>
      ) : null}

      <form className="grid gap-5 pt-4" onSubmit={handleSubmit}>
        <label className="sr-only" htmlFor="switch-voucher-code">
          Full voucher code
        </label>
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
          className={`${styles.form.input} text-center font-mono uppercase tracking-[0.18em]`}
        />

        <button
          type="submit"
          className={styles.button.primary}
          disabled={!isComplete || isSwitching}
          aria-busy={isSwitching}
        >
          Claim Session / Switch Device
        </button>
      </form>

      {isSwitching ? (
        <p role="status" className={`m-0 mt-3 ${styles.text.hint}`}>
          Switching to this device...
        </p>
      ) : null}
    </article>
  )
}
