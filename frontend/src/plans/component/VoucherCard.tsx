import { useEffect, useMemo, useState, type FormEvent } from 'react'

import { ApiError } from '@/core/api/client'
import { styles } from '@/core/global_theme/styles'
import {
  buildStatusDestination,
  parseAllowedRouterLoginUrl,
  submitToRouter,
} from '@/vouchers/service/routerLogin'
import {
  publicVoucherService,
  redeemCooldownSeconds,
  redeemErrorMessage,
  switchRequiredInfo,
  type SwitchRequiredInfo,
} from '@/vouchers/service/publicVoucherService'

// Canonical shape is XXXX-XXXX-XXXXX (13 characters).
const VOUCHER_HEAD_LENGTH = 8
const VOUCHER_LENGTH = 13

/** Persisted so a reload mid-cool-down cannot hammer `/public/redeem` again. */
const COOLDOWN_STORAGE_KEY = 'dioresaconnect:redeem-cooldown-until'

function readCooldownUntil(): number {
  try {
    const stored = Number(window.localStorage.getItem(COOLDOWN_STORAGE_KEY))
    return Number.isFinite(stored) && stored > Date.now() ? stored : 0
  } catch {
    return 0
  }
}

function storeCooldownUntil(until: number): void {
  try {
    if (until > Date.now()) {
      window.localStorage.setItem(COOLDOWN_STORAGE_KEY, String(until))
    } else {
      window.localStorage.removeItem(COOLDOWN_STORAGE_KEY)
    }
  } catch {
    // See readCooldownUntil.
  }
}

function formatCooldown(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  return `${minutes}:${rest.toString().padStart(2, '0')}`
}

/** `abcd1234efgh` -> `ABCD-1234-EFGH`. */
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

/**
 * Voucher redemption card.
 *
 * The customer types only the voucher code (physical cards and saved trial
 * vouchers already carry it). The server redeems/provisions the voucher and
 * returns a one-time handoff containing the long RADIUS username/password and
 * a server-derived allowlisted router login URL; the browser then submits that
 * login so the device gets internet immediately.
 */
interface VoucherCardProps {
  portalToken?: string | null
  branchSlug?: string | null
  portalKey?: string | null
  onSwitchRequired?: (info: SwitchRequiredInfo) => void
  /** `dark` renders the glass card over the tower background (branch portal). */
  variant?: 'light' | 'dark'
}

export function VoucherCard({
  portalToken = null,
  branchSlug = null,
  portalKey = null,
  onSwitchRequired,
  variant = 'light',
}: VoucherCardProps = {}) {
  const isDark = variant === 'dark'
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [isActivating, setIsActivating] = useState(false)

  const [cooldownUntil, setCooldownUntil] = useState(readCooldownUntil)
  const [now, setNow] = useState(() => Date.now())
  const cooldownLeft = Math.max(0, Math.ceil((cooldownUntil - now) / 1000))
  const isCoolingDown = cooldownLeft > 0

  useEffect(() => {
    if (!isCoolingDown) {
      if (cooldownUntil !== 0) {
        storeCooldownUntil(0)
        setCooldownUntil(0)
      }
      return
    }
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [isCoolingDown, cooldownUntil])

  const formatted = useMemo(() => formatVoucherCode(code), [code])
  const cleaned = formatted.replace(/-/g, '')
  const isComplete = cleaned.length === VOUCHER_LENGTH
  const isOnHotspot = Boolean(portalToken)

  /**
   * Always build the post-login destination on the portal origin; never trust
   * `dst` or any other URL supplied in the public query string.
   */
  function statusDestination(handoffToken?: string | null): string {
    return buildStatusDestination(handoffToken)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!portalToken || !isComplete || isActivating || isCoolingDown) {
      return
    }

    setError(null)
    setIsActivating(true)
    try {
      const redeemed = await publicVoucherService.redeem({
        voucher_code: cleaned,
        portal_token: portalToken,
        branch_slug: branchSlug ?? undefined,
        portal_key: portalKey ?? undefined,
      })
      if (!redeemed.handoff_token) {
        throw new Error('Missing handoff token')
      }
      const handoff = await publicVoucherService.handoff({
        voucher_code: cleaned,
        handoff_token: redeemed.handoff_token,
        branch_slug: branchSlug ?? undefined,
        portal_key: portalKey ?? undefined,
      })
      if (!handoff.router_login_url) {
        throw new Error('Router login endpoint is not available')
      }
      const loginUrl = parseAllowedRouterLoginUrl(handoff.router_login_url)
      submitToRouter(
        loginUrl,
        handoff.username,
        handoff.password,
        statusDestination(handoff.status_token),
      )
    } catch (cause) {
      const cooldown = redeemCooldownSeconds(cause)
      if (cooldown !== null) {
        const until = Date.now() + cooldown * 1000
        storeCooldownUntil(until)
        setNow(Date.now())
        setCooldownUntil(until)
        setIsActivating(false)
        return
      }
      const switchInfo = switchRequiredInfo(cause)
      if (switchInfo) {
        setError(null)
        setIsActivating(false)
        onSwitchRequired?.(switchInfo)
        return
      }
      setError(
        cause instanceof Error && !(cause instanceof ApiError)
          ? 'Could not activate this voucher. Check the code and try again.'
          : redeemErrorMessage(cause),
      )
      setIsActivating(false)
    }
  }

  const cardBg = isDark
    ? styles.bg.darkBlur
    : 'bg-[var(--bg-soft)]'
  const headingTone = isDark
    ? '!text-white'
    : '!text-[var(--main-dark)]'
  const hintTone = isDark ? '!text-white/70' : ''

  return (
    <article
      className={`${cardBg} p-4 md:p-5 space-y-2 md:space-y-0 bottom-0 rounded-xl`}
    >
      <p className={`mb-0 ${headingTone} ${styles.text.h4}`}>
        Have a voucher? Type it here.
      </p>

      {error ? (
        <p role="alert" className={styles.form.notice}>
          {error}
        </p>
      ) : null}

      <form className="grid gap-5 pt-5" onSubmit={handleSubmit}>
        <label className="sr-only" htmlFor="voucher-code">
          Voucher code
        </label>
        <input
          id="voucher-code"
          type="text"
          inputMode="text"
          autoComplete="off"
          spellCheck={false}
          maxLength={16}
          placeholder="____-____-_____"
          value={formatted}
          onChange={(event) => setCode(event.target.value)}
          className={
            isDark
              ? 'min-w-0 flex-1 rounded-xl border-0 bg-black/40 px-3 py-4 font-mono text-sm text-white placeholder:text-white/35 focus:border-white/70 focus:outline-none text-center uppercase tracking-[0.18em]'
              : `${styles.form.input} text-center font-mono uppercase tracking-[0.18em]`
          }
        />

        <button
          type="submit"
          className={
            isDark
              ? `inline-flex items-center justify-center rounded-xl px-6 py-4 text-xs font-bold uppercase tracking-[0.08em] text-white disabled:cursor-not-allowed disabled:opacity-50 ${styles.bg.glass}`
              : styles.button.primary
          }
          disabled={
            !isComplete || !isOnHotspot || isActivating || isCoolingDown
          }
        >
          {isActivating
            ? 'Activating...'
            : isCoolingDown
              ? `Retry in ${formatCooldown(cooldownLeft)}`
              : 'Activate'}
        </button>
      </form>

      {isCoolingDown ? (
        <p
          role="status"
          className={`m-0 mt-3 ${hintTone} ${styles.text.hint}`}
        >
          Too many attempts from this device. Activation is paused - try again
          in {formatCooldown(cooldownLeft)}.
        </p>
      ) : null}

      {isOnHotspot ? null : (
        <p className={`m-0 mt-3 ${hintTone} ${styles.text.hint}`}>
          Join the hotspot Wi-Fi first - this card activates your voucher
          automatically once you are on it.
        </p>
      )}
    </article>
  )
}
