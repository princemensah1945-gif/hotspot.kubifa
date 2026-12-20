import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'

import { ApiError } from '@/core/api/client'
import { styles } from '@/core/global_theme/styles'
import {
  publicVoucherService,
  redeemCooldownSeconds,
  redeemErrorMessage,
} from '@/vouchers/service/publicVoucherService'

// Canonical shape is XXXX-XXXX-XXXX-YYYYY: 12 random characters plus the
// five-character hidden username RADIUS authorises on.
const VOUCHER_HEAD_LENGTH = 12
const VOUCHER_LENGTH = 17

/** Persisted so a reload mid-cool-down cannot hammer `/public/redeem` again. */
const COOLDOWN_STORAGE_KEY = 'dioresaconnect:redeem-cooldown-until'

function readCooldownUntil(): number {
  try {
    const stored = Number(window.localStorage.getItem(COOLDOWN_STORAGE_KEY))
    return Number.isFinite(stored) && stored > Date.now() ? stored : 0
  } catch {
    // Private mode / storage disabled: the in-memory lock still applies.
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

/** `185` -> `3:05` (mm:ss, minutes unbounded). */
function formatCooldown(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  return `${minutes}:${rest.toString().padStart(2, '0')}`
}

/** Codes already provisioned in RADIUS - a retry may go straight to the NAS. */
const ALREADY_PROVISIONED = new Set(['voucher_already_used', 'voucher_in_use'])

/** `abcd1234efgh5678z` -> `ABCD-1234-EFGH-5678Z` (design-only helper). */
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
 * Only http(s) is accepted: `?login=` is authored by the router's interception
 * page, but it is still attacker-controlled input on a public URL.
 */
function readRouterLoginUrl(raw: string | null): string | null {
  if (!raw) return null
  try {
    const url = new URL(raw)
    return url.protocol === 'http:' || url.protocol === 'https:'
      ? url.toString()
      : null
  } catch {
    return null
  }
}

/**
 * Voucher redemption card.
 *
 * The voucher form lives HERE (the design), not on the RouterOS page. When the
 * portal is opened from a hotspot interception the URL carries `login` (the
 * router's `/login`), `dst` (original destination) and `mac` (the client).
 *
 * Activate then: `POST /public/redeem` (claims the code + provisions RADIUS),
 * then submits this form to the router, which authenticates the device and
 * redirects to the hotspot's own `/status` page (not the original destination,
 * and never the router's WebFig login). With no router in the URL - the owner
 * portal, or a customer browsing from home - the button is disabled and the
 * card explains that the hotspot is required.
 */
export function VoucherCard() {
  const [searchParams] = useSearchParams()
  const { branchId } = useParams<{ branchId?: string }>()

  const routerLoginUrl = readRouterLoginUrl(searchParams.get('login'))
  const destination = searchParams.get('dst') ?? ''
  const macAddress = searchParams.get('mac') ?? ''
  // RouterOS bounces a failed login back with `?error=...&username=...`.
  // That username is only the five-character RADIUS block, so it cannot be
  // used to rebuild the full code the customer typed.
  const bouncedError = searchParams.get('error') ?? ''
  const bouncedCode = searchParams.get('username') ?? ''

  const [code, setCode] = useState(() =>
    bouncedCode.replace(/[^a-zA-Z0-9]/g, '').length === VOUCHER_LENGTH
      ? formatVoucherCode(bouncedCode)
      : '',
  )
  const [error, setError] = useState<string | null>(bouncedError || null)
  const [isActivating, setIsActivating] = useState(false)
  const formRef = useRef<HTMLFormElement>(null)
  const dstRef = useRef<HTMLInputElement>(null)

  // 429 lock: the backend rejects repeated redeem attempts from one IP, so the
  // card pauses itself for the cooldown it sends back instead of retrying.
  const [cooldownUntil, setCooldownUntil] = useState(readCooldownUntil)
  const [now, setNow] = useState(() => Date.now())
  const cooldownLeft = Math.max(
    0,
    Math.ceil((cooldownUntil - now) / 1000),
  )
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
  // RADIUS authorises the LAST block only (the hidden username); the customer
  // types the full code, but RouterOS must receive just those five characters.
  const radiusUsername = cleaned.slice(VOUCHER_HEAD_LENGTH)
  const isOnHotspot = routerLoginUrl !== null

  /**
   * Where RouterOS sends the browser AFTER a successful login.
   *
   * The router can only serve its own pages (and `/` there is WebFig), so the
   * customer is dropped on the portal session page instead. The allowance and
   * usage come from `/public/session` - no router-side numbers are needed.
   */
  function statusDestination(): string {
    if (routerLoginUrl === null) return destination

    const path = branchId ? `/b/${branchId}/session` : '/'
    const url = new URL(path, window.location.origin)
    if (macAddress) url.searchParams.set('mac', macAddress)
    return url.toString()
  }

  /** Redirect the post-login hop, then let the browser submit to the router. */
  function submitToRouter() {
    if (dstRef.current) dstRef.current.value = statusDestination()
    formRef.current?.submit()
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!isOnHotspot || !isComplete || isActivating || isCoolingDown) return

    setError(null)
    setIsActivating(true)

    // No MAC (older template): let the router authenticate directly. RADIUS
    // still decides whether the code is valid.
    if (!macAddress) {
      submitToRouter()
      return
    }

    try {
      await publicVoucherService.redeem({
        voucher_code: cleaned,
        mac_address: macAddress,
      })
      // Redeemed and provisioned: hand the device to RouterOS for login.
      submitToRouter()
    } catch (cause) {
      // The RADIUS user is already provisioned for these states, so a retry
      // must not be trapped on the portal: let the router authenticate and
      // decide (it will bounce with its own error if the code is wrong).
      if (
        cause instanceof ApiError &&
        ALREADY_PROVISIONED.has(cause.code)
      ) {
        submitToRouter()
        return
      }

      // 429: stop submitting and lock the button. The countdown (not the
      // generic error banner) explains the pause, so the card stays quiet.
      const cooldown = redeemCooldownSeconds(cause)
      if (cooldown !== null) {
        const until = Date.now() + cooldown * 1000
        storeCooldownUntil(until)
        setNow(Date.now())
        setCooldownUntil(until)
        setIsActivating(false)
        return
      }

      setError(redeemErrorMessage(cause))
      setIsActivating(false)
    }
  }

  return (
    <article className="bg-[var(--bg-soft)] p-2 md:p-5  space-y-2 md:space-y-0 bottom-0 rounded-xl">
      {/* <header className="flex items-start justify-between gap-3">
        <h2 className={`m-0 ${styles.text.h3} `}>Voucher</h2>
      </header> */}

      <p className={`mb-0 !text-[var(--main-dark)] ${styles.text.h4}`}>
        Have a voucher? Type it here.
      </p>

      {error ? (
        <p role="alert" className={styles.form.notice}>
          {error}
        </p>
      ) : null}

      <form
        ref={formRef}
        className="grid gap-8 pt-5"
        action={routerLoginUrl ?? undefined}
        method="post"
        onSubmit={handleSubmit}
      >
        {destination ? (
          <input ref={dstRef} type="hidden" name="dst" value={destination} />
        ) : (
          <input ref={dstRef} type="hidden" name="dst" value={statusDestination()} />
        )}
        <input type="hidden" name="popup" value="false" />
        {/* RouterOS always expects a password field; vouchers authenticate on
            the code alone (radcheck has Auth-Type := Accept). */}
        <input type="hidden" name="password" value="" />
        {/* radcheck is keyed on the last five characters - never the full code. */}
        <input type="hidden" name="username" value={radiusUsername} />

        <label className="sr-only" htmlFor="voucher-code">
          Voucher code
        </label>
        <input
          id="voucher-code"
          type="text"
          inputMode="text"
          autoComplete="off"
          spellCheck={false}
          maxLength={20}
          placeholder="____-____-____-_____"
          value={formatted}
          onChange={(event) => setCode(event.target.value)}
          className={`${styles.form.input} text-center font-mono uppercase tracking-[0.18em]`}
        />

        <button
          type="submit"
          className={styles.button.primary}
          disabled={!isComplete || !isOnHotspot || isActivating || isCoolingDown}
        >
          {isActivating
            ? 'Activating...'
            : isCoolingDown
              ? `Retry in ${formatCooldown(cooldownLeft)}`
              : 'Activate'}
        </button>
      </form>

      {isCoolingDown ? (
        <p role="status" className={`m-0 mt-3 ${styles.text.hint}`}>
          Too many attempts from this device. Activation is paused - try again
          in {formatCooldown(cooldownLeft)}.
        </p>
      ) : null}

      {isOnHotspot ? null : (
        <p className={`m-0 mt-3 ${styles.text.hint}`}>
          Join the hotspot Wi-Fi first - this card activates your voucher
          automatically once you are on it.
        </p>
      )}
    </article>
  )
}
