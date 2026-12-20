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
