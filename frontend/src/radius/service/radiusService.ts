/**
 * RADIUS configuration API (`/api/v1/radius`).
 *
 * The status badge is refreshed by polling `list()`; `check()` asks the backend
 * to send a Status-Server probe immediately.
 */

import { ApiError, apiFetch } from '@/core/api/client'

export type RadiusStatus = 'ACTIVE' | 'UNREACHABLE' | 'UNKNOWN'

export interface RadiusConfig {
  id: number
  name: string
  server_ip: string
  secret: string
  auth_port: number
  acct_port: number
  is_default: boolean
  status: RadiusStatus
  has_secret: boolean
  last_checked: string | null
  created_at: string | null
  updated_at: string | null
}

export interface RadiusCreateInput {
  name: string
  server_ip: string
  secret: string
  auth_port: number
  acct_port: number
}

export interface RadiusUpdateInput {
  name?: string
  server_ip?: string
  secret?: string
  auth_port?: number
  acct_port?: number
}

export interface RadiusApplyTarget {
  device_id: number
  host_ip: string
  ok: boolean
  error: string | null
}

export interface RadiusApplyResult {
  config_id: number
  name: string
  server_ip: string
  applied: number
  results: RadiusApplyTarget[]
}

export const radiusService = {
  list(signal?: AbortSignal): Promise<RadiusConfig[]> {
    return apiFetch<RadiusConfig[]>('/radius', { signal })
  },

  get(id: number, signal?: AbortSignal): Promise<RadiusConfig> {
    return apiFetch<RadiusConfig>(`/radius/${id}`, { signal })
  },

  create(input: RadiusCreateInput): Promise<RadiusConfig> {
    return apiFetch<RadiusConfig>('/radius', { method: 'POST', body: input })
  },

  update(id: number, input: RadiusUpdateInput): Promise<RadiusConfig> {
    return apiFetch<RadiusConfig>(`/radius/${id}`, { method: 'PUT', body: input })
  },

  remove(id: number): Promise<null> {
    return apiFetch<null>(`/radius/${id}`, { method: 'DELETE' })
  },

  /** Pushes the config to the selected ACTIVE devices (`/radius/add`). */
  apply(id: number, deviceIds: number[]): Promise<RadiusApplyResult> {
    return apiFetch<RadiusApplyResult>(`/radius/${id}/apply`, {
      method: 'POST',
      body: { device_ids: deviceIds },
    })
  },

  /** Status-Server probe now; returns the updated row. */
  check(id: number): Promise<RadiusConfig> {
    return apiFetch<RadiusConfig>(`/radius/${id}/check`, { method: 'POST' })
  },
}

/** Human-friendly error text for banners and modal alerts. */
export function radiusErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong. Please try again.'
}
