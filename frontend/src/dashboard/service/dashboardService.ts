/**
 * Admin Dashboard API (`/api/v1/dashboard`).
 *
 * The summary is cached server-side for 60s; the frontend still polls every
 * 30s so the "Updated Xs ago" label and the banner stay current.
 */

import { ApiError, apiFetch } from '@/core/api/client'

export type TrendRange = '7D' | '30D'

export interface DashboardSummary {
  revenue_today: number
  active_sessions: number
  new_users_today: number
  devices_online: string
  warning_alerts: number
  critical_alerts: number
  capacity: string
  free_trial_claims: number
  free_trial_daily_cap: number
  banner_alert: string
  generated_at: string
}

export interface RevenueTrendPoint {
  date: string
  amount: number
  transactions: number
}

export interface RevenueTrendResponse {
  range: TrendRange | string
  points: RevenueTrendPoint[]
}

export interface LiveSessionsBreakdown {
  active_browsing: number
  idle_paid: number
  no_login: number
  bypassed: number
  total_connected: number
}

export interface RecentTransaction {
  id: number
  time: string
  occurred_at: string
  user: string
  plan_name: string | null
  branch_name: string | null
  source: string
  amount: number
}

export interface BranchQuickView {
  branch_id: number
  branch_name: string
  device_ip: string | null
  users_now: number
  device_status: string
  radius_status: string
  revenue_today: number
  alerts_count: number
}

export const dashboardService = {
  summary(signal?: AbortSignal): Promise<DashboardSummary> {
    return apiFetch<DashboardSummary>('/dashboard/summary', { signal })
  },

  revenueTrend(
    range: TrendRange,
    signal?: AbortSignal,
  ): Promise<RevenueTrendResponse> {
    return apiFetch<RevenueTrendResponse>(
      `/dashboard/revenue-trend?range=${range}`,
      { signal },
    )
  },

  liveSessions(signal?: AbortSignal): Promise<LiveSessionsBreakdown> {
    return apiFetch<LiveSessionsBreakdown>('/dashboard/live-sessions', {
      signal,
    })
  },

  recentTransactions(signal?: AbortSignal): Promise<RecentTransaction[]> {
    return apiFetch<RecentTransaction[]>(
      '/dashboard/recent-transactions',
      { signal },
    )
  },

  branchQuickView(signal?: AbortSignal): Promise<BranchQuickView[]> {
    return apiFetch<BranchQuickView[]>('/dashboard/branch-quick-view', {
      signal,
    })
  },
}

export function dashboardErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong. Please try again.'
}
