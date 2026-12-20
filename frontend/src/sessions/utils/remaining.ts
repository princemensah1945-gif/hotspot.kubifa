/** Time remaining until a voucher's paid window closes. */

/**
 * `2026-12-15T08:10:29` (naive UTC) -> `"2 days 4 hr left"`.
 *
 * The backend stores `expires_at` as naive UTC, so a value without a zone is
 * parsed as UTC - never as local time.
 */
export function formatRemaining(expiresAt: string | null | undefined): string {
  if (!expiresAt) return '—'
  const iso = /[Zz]|[+-]\d{2}:\d{2}$/.test(expiresAt)
    ? expiresAt
    : `${expiresAt}Z`
  const end = new Date(iso).getTime()
  if (Number.isNaN(end)) return '—'

  const ms = end - Date.now()
  if (ms <= 0) return 'expired'

  const minutes = Math.ceil(ms / 60_000)
  if (minutes < 60) return `${minutes} min left`

  const hours = Math.floor(minutes / 60)
  if (hours < 24) {
    const rest = minutes % 60
    return rest ? `${hours} hr ${rest} min left` : `${hours} hr left`
  }

  const days = Math.floor(hours / 24)
  const restHours = hours % 24
  const dayLabel = `${days} day${days === 1 ? '' : 's'}`
  return restHours ? `${dayLabel} ${restHours} hr left` : `${dayLabel} left`
}

/** True when the paid window has closed, for red "expired" styling. */
export function isExpired(expiresAt: string | null | undefined): boolean {
  return formatRemaining(expiresAt) === 'expired'
}
