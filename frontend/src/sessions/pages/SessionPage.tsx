import { LogOut, RefreshCw, Wifi } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'

import { styles } from '@/core/global_theme/styles'
import { usePublicSession } from '@/sessions/hook/usePublicSession'
import {
  formatBytes,
  formatSeconds,
  publicSessionService,
} from '@/sessions/service/publicSessionService'

/**
 * Session page (`/:branchSlug/:portalKey/session?mac=...`) - where the hotspot
 * customer lands after logging in.
 *
 * The router cannot render this design, so the NAS redirects here and the page
 * reads the allowance/usage from the API (voucher snapshot + RADIUS accounting).
 * Log out removes the live session from the router, then returns to the portal.
 */
export function SessionPage() {
  const { branchSlug = '', portalKey = '' } = useParams<{
    branchSlug: string
    portalKey: string
  }>()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()

  const macHint = searchParams.get('mac') ?? null
  const portalPath =
    branchSlug && portalKey
      ? `/${branchSlug.toLowerCase()}/${portalKey.toLowerCase()}`
      : '/'

  const { session, isLoading, error, refresh } = usePublicSession(macHint, {
    pollIntervalMs: 15_000,
  })
  const [isLoggingOut, setIsLoggingOut] = useState(false)

  async function handleLogout() {
    if (isLoggingOut) return

    setIsLoggingOut(true)
    try {
      await publicSessionService.logout()
    } catch {
      // The router may already have dropped the session; never trap the user
      // on this page because of it.
    }
    navigate(`${portalPath}?logged_out=1`, { replace: true })
  }

  const usedPercent =
    session?.allowance_seconds && session.allowance_seconds > 0
      ? Math.min(100, Math.round((session.used_seconds / session.allowance_seconds) * 100))
      : 0

  return (
    <section aria-labelledby="session-heading">
      <h1
        id="session-heading"
        className="m-0 text-[22px] md:text-[27px] xl:text-[27px] font-bold font-display text-white"
      >
        {session?.status === 'EXPIRED'
          ? 'Your session has ended'
          : session?.status === 'HIDDEN'
            ? 'Your free trial has ended'
            : session?.status === 'NOT_FOUND'
              ? 'No active session'
              : session?.status === 'DISCONNECTED'
                ? 'You are disconnected'
                : session?.status === 'UNKNOWN'
                  ? 'Checking your connection'
                  : 'You are connected'}
      </h1>

      <div className="mt-6 grid gap-5 md:grid-cols-[minmax(0,1fr)_18rem] xl:grid-cols-[minmax(0,1fr)_20rem]">
        <article className="rounded-xl border border-[var(--text)] bg-[var(--bg-main)] p-4 md:p-5">
          {error ? (
            <p role="alert" className={styles.form.notice}>
              {error}
            </p>
          ) : null}

          {isLoading && session === null ? (
            <p className="m-0 text-sm text-[var(--muted)]">Loading your session...</p>
          ) : session === null ? null : session.status === 'NOT_FOUND' ? (
            <>
              <p className="m-0 text-sm text-[var(--muted)]">
                We could not find a voucher used by this device. Buy a bundle or
                activate a voucher to get online.
              </p>
              <Link to={portalPath} className={styles.button.primary}>
                Go to the portal
              </Link>
            </>
          ) : session.status === 'HIDDEN' ? (
            <>
              <p className="m-0 text-sm text-[var(--muted)]">
                This trial is no longer available. Choose a paid bundle to stay
                online.
              </p>
              <Link to={portalPath} className={styles.button.primary}>
                View paid bundles
              </Link>
            </>
          ) : (
            <>
              <div className="flex items-start justify-between gap-3">
                <p className="m-0 inline-flex items-center gap-2 text-sm font-semibold text-[var(--accent)]">
                  <Wifi className="h-4 w-4" aria-hidden="true" />
                  {session.status === 'ACTIVE'
                    ? 'Online'
                    : session.status === 'EXPIRED'
                      ? 'Expired'
                      : session.status === 'UNKNOWN'
                        ? 'Status unavailable'
                        : 'Disconnected'}
                </p>
                {session.voucher_code ? (
                  <span className="shrink-0 font-mono text-[11px] text-[var(--muted)]">
                    {session.voucher_code}
                  </span>
                ) : null}
              </div>

              <dl className="m-0 mt-4 grid gap-3">
                <div className="flex items-baseline justify-between gap-3 border-b border-dashed border-[var(--bg-soft)] pb-2">
                  <dt className="m-0 text-sm text-[var(--muted)]">Billing</dt>
                  <dd className="m-0 font-mono text-sm font-bold text-[var(--accent)]">
                    {session.billing ?? '-'}
                  </dd>
                </div>
                <div className="flex items-baseline justify-between gap-3 border-b border-dashed border-[var(--bg-soft)] pb-2">
                  <dt className="m-0 text-sm text-[var(--muted)]">Used</dt>
                  <dd className="m-0 font-mono text-sm font-bold">
                    {formatSeconds(session.used_seconds)}
                  </dd>
                </div>
                <div className="flex items-baseline justify-between gap-3 border-b border-dashed border-[var(--bg-soft)] pb-2">
                  <dt className="m-0 text-sm text-[var(--muted)]">Remaining</dt>
                  <dd className="m-0 font-mono text-sm font-bold">
                    {session.remaining_seconds === null
                      ? '-'
                      : formatSeconds(session.remaining_seconds)}
                  </dd>
                </div>
                <div className="flex items-baseline justify-between gap-3 border-b border-dashed border-[var(--bg-soft)] pb-2">
                  <dt className="m-0 text-sm text-[var(--muted)]">Data</dt>
                  <dd className="m-0 font-mono text-sm font-bold">
                    {formatBytes(session.bytes_in)} / {formatBytes(session.bytes_out)}
                  </dd>
                </div>
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="m-0 text-sm text-[var(--muted)]">Device</dt>
                  <dd className="m-0 font-mono text-sm font-bold">
                    {session.client_ip ?? macHint ?? '-'}
                  </dd>
                </div>
              </dl>

              {session.allowance_seconds ? (
                <div
                  className="mt-4 h-2 w-full overflow-hidden rounded-full bg-[var(--bg-soft)]"
                  role="progressbar"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={usedPercent}
                  aria-label="Time used"
                >
                  <div
                    className="h-full rounded-full bg-[var(--accent)]"
                    style={{ width: `${usedPercent}%` }}
                  />
                </div>
              ) : null}

              <div className="mt-5 grid gap-3">
                {session.status === 'ACTIVE' || session.status === 'UNKNOWN' ? (
                  <button
                    type="button"
                    onClick={handleLogout}
                    disabled={isLoggingOut}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-3 text-xs font-bold uppercase tracking-[0.08em] text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)] disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    <LogOut className="h-4 w-4" aria-hidden="true" />
                    {isLoggingOut ? 'Logging out...' : 'Log out'}
                  </button>
                ) : null}

                <Link
                  to={`${portalPath}?buy=1`}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-[var(--text)] px-4 py-3 text-xs font-bold uppercase tracking-[0.08em] text-[var(--text)] no-underline transition hover:border-[var(--accent)] hover:text-[var(--accent)]"
                >
                  {session.status === 'ACTIVE' ? 'Buy more time' : 'Buy a bundle'}
                </Link>
              </div>

              <button
                type="button"
                onClick={refresh}
                className="mt-3 inline-flex items-center gap-1.5 border-0 bg-transparent p-0 text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--muted)]"
              >
                <RefreshCw className="h-3 w-3" aria-hidden="true" />
                Refresh
              </button>
            </>
          )}
        </article>
      </div>
    </section>
  )
}
