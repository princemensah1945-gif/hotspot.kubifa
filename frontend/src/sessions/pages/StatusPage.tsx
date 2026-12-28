import { LogOut, RefreshCw } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'

import { readLastPortalBranch } from '@/plans/service/portalBranch'
import { usePublicSession } from '@/sessions/hook/usePublicSession'
import {
  formatBytes,
  formatSeconds,
  publicSessionService,
  sessionErrorMessage,
  voucherLookupErrorMessage,
  type CustomerSession,
  type CustomerSessionStatus,
} from '@/sessions/service/publicSessionService'

const POLL_INTERVAL_MS = 15_000
const VOUCHER_HEAD_LENGTH = 8
const VOUCHER_LENGTH = 13

/** `wfr7abcd12345` -> `WFR7-ABCD-12345`. */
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

function statusLabel(status: CustomerSessionStatus): string {
  switch (status) {
    case 'ACTIVE':
      return 'Connected'
    case 'DISCONNECTED':
      return 'Disconnected'
    case 'EXPIRED':
      return 'Expired'
    case 'HIDDEN':
      return 'Unavailable'
    case 'UNKNOWN':
      return 'Status unavailable'
    case 'NOT_FOUND':
      return 'No session'
  }
}

function hotspotName(session: CustomerSession | null): string {
  const base =
    session?.branch_name?.trim() ||
    session?.branch_location?.trim() ||
    'Kubifa'
  return /hotspot$/i.test(base) ? base : `${base} Hotspot`
}

function formatUpdated(value: string | null): string {
  if (!value) return '—'
  const normalised = /([zZ]|[+-]\d{2}:?\d{2})$/.test(value)
    ? value
    : `${value}Z`
  const parsed = new Date(normalised)
  if (Number.isNaN(parsed.getTime())) return '—'
  return parsed.toLocaleTimeString(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

function formatRemaining(value: number | null): string {
  return value === null ? '—' : formatSeconds(value)
}

/**
 * Public hotspot status page (`/status`) - the external HTTPS landing page
 * after a router login. It is deliberately outside `MainLayout` (no admin
 * header/footer/card) and uses the signed customer_session cookie instead of
 * trusting any MAC/IP/session id in the URL.
 */
export function StatusPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const macHint = searchParams.get('mac') ?? null
  const urlStatusToken = searchParams.get('token') ?? searchParams.get('t')
  const branchParam = Number(searchParams.get('branch_id'))
  const branchIdHint =
    Number.isInteger(branchParam) && branchParam > 0
      ? branchParam
      : readLastPortalBranch()
  const [exchangeReady, setExchangeReady] = useState(!urlStatusToken)
  const [exchangeError, setExchangeError] = useState<string | null>(null)
  const [voucherCode, setVoucherCode] = useState('')
  const [isLookingUp, setIsLookingUp] = useState(false)
  const [lookupError, setLookupError] = useState<string | null>(null)
  const {
    session,
    isLoading: isSessionLoading,
    error: sessionError,
    errorStatus,
    refresh,
  } = usePublicSession(macHint, {
    pollIntervalMs: POLL_INTERVAL_MS,
    enabled: exchangeReady,
  })
  const [isLoggingOut, setIsLoggingOut] = useState(false)
  const [logoutError, setLogoutError] = useState<string | null>(null)

  useEffect(() => {
    if (!urlStatusToken) return
    let cancelled = false
    setExchangeReady(false)
    setExchangeError(null)
    publicSessionService
      .exchange(urlStatusToken)
      .then(() => {
        if (cancelled) return
        window.history.replaceState({}, '', '/status')
        setExchangeReady(true)
      })
      .catch((cause: unknown) => {
        if (cancelled) return
        window.history.replaceState({}, '', '/status')
        setExchangeError(sessionErrorMessage(cause))
      })
    return () => {
      cancelled = true
    }
  }, [urlStatusToken])

  const portalPath = session?.branch_id
    ? `/b/${session.branch_id}`
    : branchIdHint
      ? `/b/${branchIdHint}`
      : '/'
  const error = exchangeError ?? sessionError
  const effectiveErrorStatus = exchangeError ? 401 : errorStatus
  const authError = effectiveErrorStatus === 401 || effectiveErrorStatus === 403
  const isLoading = exchangeReady ? isSessionLoading : !exchangeError

  async function handleVoucherLookup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const code = voucherCode.trim()
    if (!code || isLookingUp) return
    setIsLookingUp(true)
    setLookupError(null)
    try {
      await publicSessionService.lookup(code)
      setVoucherCode('')
      setExchangeError(null)
      if (exchangeReady) {
        refresh()
      } else {
        setExchangeReady(true)
      }
    } catch (cause: unknown) {
      setLookupError(voucherLookupErrorMessage(cause))
    } finally {
      setIsLookingUp(false)
    }
  }
  async function handleLogout() {
    if (isLoggingOut) return
    setIsLoggingOut(true)
    setLogoutError(null)
    try {
      // Cookie-bound logout: never rely on the URL's optional ?mac= hint.
      await publicSessionService.logout()
      navigate(`${portalPath}?logged_out=1`, { replace: true })
    } catch (cause) {
      setLogoutError(
        cause instanceof Error
          ? cause.message
          : 'Could not log out. Please try again.',
      )
      setIsLoggingOut(false)
    }
  }

  const rows =
    session === null
      ? []
      : [
          {
            label: 'Plan',
            value: session.plan_name ?? session.billing ?? '—',
          },
          {
            label: 'IP address',
            value: session.client_ip ?? macHint ?? '—',
          },
          {
            label: 'Upload',
            value: formatBytes(session.bytes_in),
          },
          {
            label: 'Download',
            value: formatBytes(session.bytes_out),
          },
          ...(session.data_limit_gb !== null
            ? [
                {
                  label: 'Data left',
                  value: formatBytes(session.remaining_bytes ?? 0),
                },
              ]
            : []),
          {
            label: 'Connected',
            value: formatSeconds(session.used_seconds),
          },
          {
            label: 'Left',
            value: formatRemaining(session.remaining_seconds),
          },
          {
            label: 'Status',
            value: statusLabel(session.status),
          },
          {
            label: 'Last updated',
            value: formatUpdated(session.last_updated),
          },
        ]

  const canLogout =
    session !== null &&
    !session.read_only &&
    (session.status === 'ACTIVE' ||
      session.status === 'UNKNOWN' ||
      session.status === 'DISCONNECTED')

  return (
    <div
      className="relative min-h-screen w-full overflow-hidden bg-black text-white"
      style={{
        backgroundImage: "url('/tower_b.jpg')",
        backgroundSize: 'cover',
        backgroundPosition: 'center',
      }}
    >
      <div aria-hidden="true" className="absolute inset-0 bg-black/[0.65]" />

      <main className="relative z-10 mx-auto flex min-h-screen w-full max-w-xl flex-col justify-center px-6 py-10">
        <h1 className="m-0 font-display text-3xl font-bold leading-tight text-white md:text-4xl">
          Hey, you are connected to {hotspotName(session)}
        </h1>

        {isLoading && session === null ? (
          <p className="mt-8 text-sm text-white/75">Loading your session...</p>
        ) : error && session === null ? (
          <div className="mt-8">
            <p role="alert" className="m-0 text-sm text-white/80">
              {error}
            </p>
            {authError ? (
              <>
                <Link
                  to={portalPath}
                  className="mt-5 inline-flex items-center justify-center gap-2 rounded-xl border-0 bg-white/15 px-6 py-4 text-xs font-bold uppercase tracking-[0.08em] text-white no-underline backdrop-blur transition hover:bg-white/25"
                >
                  Reconnect via Wi-Fi Portal
                </Link>
                <form
                  onSubmit={handleVoucherLookup}
                  className="mt-6 rounded-2xl border-0 bg-black/30 p-5 backdrop-blur"
                >
                  <label
                    htmlFor="status-voucher-code"
                    className="block text-xs font-semibold uppercase tracking-[0.08em] text-white/75"
                  >
                    Enter Voucher Code to Check Balance
                  </label>
                  <div className="mt-3 flex flex-col gap-2 sm:flex-row">
                    <input
                      id="status-voucher-code"
                      type="text"
                      autoComplete="off"
                      maxLength={15}
                      value={voucherCode}
                      onChange={(event) =>
                        setVoucherCode(formatVoucherCode(event.target.value))
                      }
                      placeholder="XXXX-XXXX-XXXXX"
                      className="min-w-0 flex-1 rounded-xl border-0  bg-black/40 px-3 py-4 font-mono text-sm text-white placeholder:text-white/35 focus:border-white/70 focus:outline-none"
                    />
                    <button
                      type="submit"
                      disabled={isLookingUp || !voucherCode.trim()}
                      className="inline-flex items-center justify-center rounded-xl bg-white/15 px-6 py-4 text-xs font-bold uppercase tracking-[0.08em] text-white transition hover:bg-white/25 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {isLookingUp ? 'Checking...' : 'Check Balance'}
                    </button>
                  </div>
                  {lookupError ? (
                    <p role="alert" className="mt-3 text-xs text-amber-200">
                      {lookupError}
                    </p>
                  ) : null}
                </form>
              </>
            ) : (
              <>
                <button
                  type="button"
                  onClick={refresh}
                  className="mt-5 inline-flex items-center justify-center gap-2 rounded-xl border-0 bg-white/15 px-6 py-5 text-xs font-bold uppercase tracking-[0.08em] text-white backdrop-blur transition hover:bg-white/25"
                >
                  <RefreshCw className="h-4 w-4" aria-hidden="true" />
                  Try again
                </button>
                <Link
                  to={portalPath}
                  className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-xl border-0 bg-white/15 px-6 py-5 text-xs font-bold uppercase tracking-[0.08em] text-white no-underline backdrop-blur transition hover:bg-white/25"
                >
                  Open portal
                </Link>
              </>
            )}
          </div>
        ) : session?.status === 'NOT_FOUND' ? (
          <div className="mt-8">
            <p className="m-0 text-sm text-white/80">
              We could not find a session for this device. Join the hotspot
              Wi-Fi and activate a voucher on the portal.
            </p>
            <button
              type="button"
              onClick={() => navigate(portalPath)}
              className="mt-5 inline-flex items-center justify-center gap-2 rounded-xl border-0 bg-white/15 px-6 py-4 text-xs font-bold uppercase tracking-[0.08em] text-white backdrop-blur transition hover:bg-white/25"
            >
              Go to the portal
            </button>
          </div>
        ) : session !== null ? (
          <>
            <dl className="mt-8">
              {rows.map((row, index) => (
                <div
                  key={row.label}
                  className="flex items-baseline justify-between gap-6 py-4"
                  style={{
                    borderBottom:
                      index < rows.length - 1
                        ? '1px solid rgba(255, 255, 255, 0.2)'
                        : undefined,
                  }}
                >
                  <dt className="m-0 text-sm text-white/70">{row.label}</dt>
                  <dd className="m-0 text-right font-mono text-sm font-semibold text-white md:text-base">
                    {row.value}
                  </dd>
                </div>
              ))}
            </dl>

            {error ? (
              <p role="status" className="mt-3 text-xs text-white/70">
                {error}
              </p>
            ) : null}

            {logoutError ? (
              <p role="alert" className="mt-3 text-sm text-white/80">
                {logoutError}
              </p>
            ) : null}

            <Link
              to={portalPath}
              className="mt-8 inline-flex w-full items-center justify-center gap-2 rounded-xl border-0 bg-white/15 px-6 py-4 text-xs font-bold uppercase tracking-[0.08em] text-white no-underline backdrop-blur transition hover:bg-white/25"
            >
              Buy Another Package
            </Link>

            {canLogout ? (
              <button
                type="button"
                onClick={handleLogout}
                disabled={isLoggingOut}
                className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-xl border-0 bg-white/15 px-6 py-4 text-xs font-bold uppercase tracking-[0.08em] text-white backdrop-blur transition hover:bg-white/25 disabled:cursor-not-allowed disabled:opacity-60"
              >
                <LogOut className="h-4 w-4" aria-hidden="true" />
                {isLoggingOut ? 'Logging out...' : 'Log out'}
              </button>
            ) : null}
          </>
        ) : null}
      </main>
    </div>
  )
}
