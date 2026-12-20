/** Dashboard data: one overview fetch plus a 15s summary poll. */

import { useCallback, useEffect, useState } from 'react'

import { alertService } from '@/alerts/service/alertService'
import type { Alert } from '@/alerts/service/alertService'
import {
  dashboardErrorMessage,
  dashboardService,
  type BranchQuickView,
  type DashboardSummary,
  type LiveSessionsBreakdown,
  type RecentTransaction,
  type RevenueTrendPoint,
  type TrendRange,
} from '@/dashboard/service/dashboardService'

const POLL_INTERVAL_MS = 15_000

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UseDashboardResult {
  summary: DashboardSummary | null
  trend: RevenueTrendPoint[]
  live: LiveSessionsBreakdown | null
  recent: RecentTransaction[]
  branches: BranchQuickView[]
  alerts: Alert[]
  range: TrendRange
  setRange: (value: TrendRange) => void
  isLoading: boolean
  isRefreshing: boolean
  error: string | null
  lastUpdated: string | null
  refresh: () => void
}

export function useDashboard(): UseDashboardResult {
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [trend, setTrend] = useState<RevenueTrendPoint[]>([])
  const [live, setLive] = useState<LiveSessionsBreakdown | null>(null)
  const [recent, setRecent] = useState<RecentTransaction[]>([])
  const [branches, setBranches] = useState<BranchQuickView[]>([])
  const [alerts, setAlerts] = useState<Alert[]>([])
  const [range, setRange] = useState<TrendRange>('7D')
  const [isLoading, setIsLoading] = useState(true)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [lastUpdated, setLastUpdated] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  const loadOverview = useCallback(async (signal?: AbortSignal) => {
    const failures: string[] = []
    const collect = (caught: unknown) => {
      if (!isAbortError(caught)) failures.push(dashboardErrorMessage(caught))
    }

    await Promise.all([
      dashboardService
        .summary(signal)
        .then((response) => {
          setSummary(response)
          setLastUpdated(response.generated_at)
        })
        .catch(collect),
      dashboardService.liveSessions(signal).then(setLive).catch(collect),
      dashboardService
        .recentTransactions(signal)
        .then(setRecent)
        .catch(collect),
      dashboardService
        .branchQuickView(signal)
        .then(setBranches)
        .catch(collect),
      alertService
        .list({ status: 'ACTIVE', pageSize: 50 }, signal)
        .then((response) => setAlerts(response.items))
        .catch(collect),
    ])

    if (!signal?.aborted) setError(failures[0] ?? null)
  }, [])

  const loadTrend = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const response = await dashboardService.revenueTrend(range, signal)
        if (!signal?.aborted) setTrend(response.points)
      } catch (caught: unknown) {
        if (!isAbortError(caught) && !signal?.aborted) {
          setError(dashboardErrorMessage(caught))
        }
      }
    },
    [range],
  )

  useEffect(() => {
    const controller = new AbortController()
    setIsLoading(true)
    setIsRefreshing(true)
    void Promise.all([
      loadOverview(controller.signal),
      loadTrend(controller.signal),
    ]).finally(() => {
      if (!controller.signal.aborted) {
        setIsLoading(false)
        setIsRefreshing(false)
      }
    })
    return () => controller.abort()
  }, [loadOverview, loadTrend, reloadKey])

  useEffect(() => {
    const controller = new AbortController()
    const timer = window.setInterval(() => {
      void loadOverview(controller.signal)
    }, POLL_INTERVAL_MS)
    return () => {
      window.clearInterval(timer)
      controller.abort()
    }
  }, [loadOverview])

  const refresh = useCallback(() => setReloadKey((value) => value + 1), [])

  return {
    summary,
    trend,
    live,
    recent,
    branches,
    alerts,
    range,
    setRange,
    isLoading,
    isRefreshing,
    error,
    lastUpdated,
    refresh,
  }
}
