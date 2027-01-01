/**
 * Public session API (`/api/v1/public/session`).
 *
 * The hotspot customer lands here after login; the MAC comes from the router's
 * redirect. No admin cookies are involved, so a 401 must never trigger the
 * refresh / redirect dance.
 */

import { ApiError, apiFetch } from '@/core/api/client'

export type CustomerSessionStatus =
  | 'ACTIVE'
  | 'DISCONNECTED'
  | 'EXPIRED'
  | 'HIDDEN'
  | 'UNKNOWN'
  | 'NOT_FOUND'

export interface CustomerSession {
  status: CustomerSessionStatus
  branch_id: number | null
  branch_name: string | null
  branch_location: string | null
  branch_slug?: string | null
  portal_key?: string | null
  voucher_code: string | null
  plan_name: string | null
  /** "2 hours" / "3 days" - the plan snapshot stored on the voucher. */
  billing: string | null
  max_devices: number | null
  started_at: string | null
  expires_at: string | null
  used_seconds: number
  remaining_seconds: number | null
  allowance_seconds: number | null
  bytes_in: number
  bytes_out: number
  client_ip: string | null
  data_limit_gb: number | null
  /** Exact byte fields from the API - never rounded display strings. */
  data_limit_bytes?: number | null
  bytes_used?: number
  bytes_remaining?: number | null
  data_used_gb?: number
  data_remaining_gb?: number | null
  remaining_bytes: number | null
  live: boolean
  router_reachable: boolean
  last_updated: string | null
  read_only?: boolean
}

export interface LogoutResponse {
  kicked: boolean
}

export const publicSessionService = {
  get(
    macAddress?: string | null,
    signal?: AbortSignal,
  ): Promise<CustomerSession> {
    const query = macAddress
      ? `?${new URLSearchParams({ mac_address: macAddress }).toString()}`
      : ''
    return apiFetch<CustomerSession>(`/public/session${query}`, {
      signal,
      authRetry: false,
      notifyUnauthorized: false,
    })
  },

  /** Exchange a redirect/SMS status token for the plan-duration cookie. */
  exchange(token: string): Promise<CustomerSession> {
    return apiFetch<CustomerSession>('/public/session/exchange', {
      method: 'POST',
      body: { token },
      authRetry: false,
      notifyUnauthorized: false,
    })
  },

  /** Restore a session cookie from a voucher code. */
  lookup(voucherCode: string): Promise<CustomerSession> {
    return apiFetch<CustomerSession>('/public/session/lookup', {
      method: 'POST',
      body: { voucher_code: voucherCode },
      authRetry: false,
      notifyUnauthorized: false,
    })
  },

  /** Removes the live session from the router's active table. */
  logout(macAddress?: string | null): Promise<LogoutResponse> {
    return apiFetch<LogoutResponse>('/public/session/logout', {
      method: 'POST',
      body: macAddress ? { mac_address: macAddress } : {},
      authRetry: false,
      notifyUnauthorized: false,
    })
  },
}

export function sessionErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return 'No active session found. Please reconnect via the Wi-Fi portal.'
    }
    if (error.status === 403) {
      return 'We could not verify this session. Please reconnect via the Wi-Fi portal.'
    }
    return error.message
  }
  return 'Could not load your session. Please try again.'
}

export function sessionErrorStatus(error: unknown): number | null {
  return error instanceof ApiError ? error.status : null
}

export function voucherLookupErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 404) {
      return 'Voucher code was not found or is not active.'
    }
    if (error.status === 429) {
      return 'Too many attempts. Please try again shortly.'
    }
    return error.message
  }
  return 'Could not check that voucher code. Please try again.'
}

export function isSessionAuthError(error: unknown): boolean {
  return (
    error instanceof ApiError && (error.status === 401 || error.status === 403)
  )
}

/** `4149` -> `"1h 9m"`. */
export function formatSeconds(total: number): string {
  const seconds = Math.max(0, Math.floor(total))
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)

  if (hours > 0 && minutes > 0) return `${hours}h ${minutes}m`
  if (hours > 0) return `${hours}h`
  if (minutes > 0) return `${minutes}m`
  return `${seconds}s`
}

/**
 * Format an API timestamp as a clear UTC clock: `2026-12-29 09:47:26 UTC`.
 * Naive timestamps are treated as UTC (the API always emits UTC).
 */
export function formatUpdatedUtc(value: string | null): string {
  if (!value) return '—'
  const normalised = /([zZ]|[+-]\d{2}:?\d{2})$/.test(value)
    ? value
    : `${value}Z`
  const parsed = new Date(normalised)
  if (Number.isNaN(parsed.getTime())) return '—'
  const pad = (part: number) => String(part).padStart(2, '0')
  return (
    `${parsed.getUTCFullYear()}-${pad(parsed.getUTCMonth() + 1)}-` +
    `${pad(parsed.getUTCDate())} ${pad(parsed.getUTCHours())}:` +
    `${pad(parsed.getUTCMinutes())}:${pad(parsed.getUTCSeconds())} UTC`
  )
}

/**
 * Exact byte formatter: never truncates fractional MB/GB away.
 *
 * Examples: 44.3 MB -> "44.3 MB", 482.7 MB -> "482.7 MB",
 * 14.49 GB -> "14.49 GB".
 */
export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 MB'

  const KB = 1024
  const MB = 1024 ** 2
  const GB = 1024 ** 3

  if (bytes >= GB) return `${(bytes / GB).toFixed(2)} GB`
  if (bytes >= MB) {
    const mb = bytes / MB
    const text = (mb >= 100 ? mb.toFixed(1) : mb.toFixed(2)).replace(
      /\.?0+$/,
      '',
    )
    return `${text} MB`
  }
  if (bytes >= KB) return `${(bytes / KB).toFixed(1)} KB`
  return `${Math.round(bytes)} B`
}
