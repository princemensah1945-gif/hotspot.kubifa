/**
 * Alerts & Incidents API (`/api/v1/alerts`).
 *
 * Alerts are raised by Celery tasks; the dashboard only triages them. The list
 * carries the four card counts so one poll refresh keeps the whole page live.
 */

import { ApiError, apiFetch } from '@/core/api/client'

export type AlertSeverity = 'CRITICAL' | 'WARNING' | 'INFO'
export type AlertStatus =
  | 'ACTIVE'
  | 'ACKNOWLEDGED'
  | 'SNOOZED'
  | 'RESOLVED'
export type AlertSourceKind = 'device' | 'system'
export type AlertRange = 'today' | '7d' | '30d' | 'all'

export interface Alert {
  id: number
  severity: AlertSeverity
  source: string
  message: string
  status: AlertStatus
  branch_id: number | null
  device_id: number | null
  dedup_key: string | null
  source_kind: AlertSourceKind
  created_at: string | null
  updated_at: string | null
  acknowledged_at: string | null
  snoozed_until: string | null
  resolved_at: string | null
  last_seen_at: string | null
}

export interface AlertSummary {
  critical: number
  warning: number
  info: number
  resolved_today: number
}

export interface AlertListResponse {
  items: Alert[]
  total: number
  page: number
  page_size: number
  summary: AlertSummary
}

export interface AlertFilters {
  severity?: AlertSeverity
  source?: string
  status?: AlertStatus
  range?: AlertRange
  page?: number
  pageSize?: number
}

export const alertSources = [
  { value: 'Device Offline', label: 'Device Offline' },
  { value: 'HTML Mismatch', label: 'HTML Mismatch' },
] as const

export const alertService = {
  list(
    filters: AlertFilters = {},
    signal?: AbortSignal,
  ): Promise<AlertListResponse> {
    const params = new URLSearchParams()
    if (filters.severity) params.set('severity', filters.severity)
    if (filters.source) params.set('source', filters.source)
    if (filters.status) params.set('status', filters.status)
    if (filters.range && filters.range !== 'all') {
      params.set('range', filters.range)
    }
    if (filters.page) params.set('page', String(filters.page))
    if (filters.pageSize) params.set('page_size', String(filters.pageSize))
    const query = params.toString()
    return apiFetch<AlertListResponse>(`/alerts${query ? `?${query}` : ''}`, {
      signal,
    })
  },

  acknowledge(id: number): Promise<Alert> {
    return apiFetch<Alert>(`/alerts/${id}/ack`, { method: 'POST' })
  },

  snooze(id: number, durationMinutes: number): Promise<Alert> {
    return apiFetch<Alert>(`/alerts/${id}/snooze`, {
      method: 'POST',
      body: { duration_minutes: durationMinutes },
    })
  },

  resolve(id: number): Promise<Alert> {
    return apiFetch<Alert>(`/alerts/${id}/resolve`, { method: 'POST' })
  },
}

export function alertErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong. Please try again.'
}
