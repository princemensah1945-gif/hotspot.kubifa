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

/** `13002342` -> `"12.4 MB"`. */
export function formatBytes(bytes: number): string {
  if (!bytes) return '0 MB'

  const units = ['B', 'KB', 'MB', 'GB']
  let value = bytes
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value.toFixed(unit > 1 && value < 10 ? 1 : 0)} ${units[unit]}`
}
