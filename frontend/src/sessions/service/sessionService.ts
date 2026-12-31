/**
 * Live Sessions API (`/api/v1/sessions`).
 *
 * The list is aggregated from every ACTIVE router. Actions are authoritative:
 * the backend asks the router, re-reads it, and only then reports success.
 */

import { ApiError, apiFetch } from '@/core/api/client'

export type SessionState =
  | 'ACTIVE'
  | 'IDLE'
  | 'CONNECTED'
  | 'BYPASSED'
  | 'BANNED'

/** `all` plus the five router states, for the table's filter menu. */
export type SessionStateFilter = 'all' | SessionState

export interface LiveSession {
  mac: string
  device_id: number
  host_ip: string
  branch_name: string | null
  branch_id: number | null
  ip: string | null
  hostname: string | null
  username: string | null
  comment: string | null
  display_name: string
  connected: string | null
  bytes_in: number
  bytes_out: number
  state: SessionState
  state_label: string
  plan_id: number | null
  plan_name: string | null
  voucher_code: string | null
  /** End of the paid window (voucher `expires_at`), naive UTC ISO. */
  expires_at: string | null
  can_kick: boolean
  /** Plan snapshot: usage duration and cycle (e.g. 12 HOURS). */
  duration: number | null
  billing_cycle: 'HOURS' | 'DAYS' | null
  /** Legacy plan snapshot field; hard expiry is derived from `expires_at`. */
  expiry_days: number | null
  allowance_seconds: number | null
  /** Usage time left (allowance minus accounted + live session time). */
  remaining_seconds: number | null
  /** Cumulative upload bytes (completed sessions + current session). */
  total_bytes_in: number
  /** Cumulative download bytes (completed sessions + current session). */
  total_bytes_out: number
  /** Data used, upload side (total_bytes_in). Table + modal render this. */
  data_used_in: number
  /** Data used, download side (total_bytes_out). Table + modal render this. */
  data_used_out: number
  /** Data used, total = data_used_in + data_used_out. */
  data_used_bytes: number
  /** Plan snapshot: data cap in GB (null = unlimited). */
  data_limit_gb: number | null
  /** Plan snapshot: FUP configured on the voucher. */
  fup_enabled: boolean
  /** True once the FUP sweep throttled this session's RADIUS speeds. */
  fup_throttled: boolean
}

export interface SessionSummary {
  total_online: number
  active: number
  idle: number
  no_login: number
  bypassed: number
  banned: number
  overloaded_routers: number
}

export interface RouterError {
  device_id: number
  host_ip: string
  message: string
}

export interface LiveSessionsResponse {
  summary: SessionSummary
  sessions: LiveSession[]
  errors: RouterError[]
  fetched_at: string
}

export type SessionAction = 'kickout' | 'reset' | 'bypass' | 'ban'

export interface SessionActionResult {
  action: string
  mac: string
  device_id: number
  host_ip: string
  state: string
  message: string
  kicked: boolean
  radius_rows_deleted: number
}

export const sessionService = {
  list(signal?: AbortSignal): Promise<LiveSessionsResponse> {
    return apiFetch<LiveSessionsResponse>('/sessions', { signal })
  },

  /**
   * `device_id` is optional and only used to disambiguate a MAC that appears
   * on more than one router.
   */
  act(
    mac: string,
    action: SessionAction,
    deviceId?: number,
  ): Promise<SessionActionResult> {
    const query = deviceId ? `?device_id=${deviceId}` : ''
    return apiFetch<SessionActionResult>(
      `/sessions/${encodeURIComponent(mac)}/${action}${query}`,
      { method: 'POST' },
    )
  },
}

export function sessionErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong. Please try again.'
}
