/** Poll the alerts endpoint every 15 seconds so the dashboard stays live. */

import { useCallback, useEffect, useRef, useState } from 'react'

import {
  alertErrorMessage,
  alertService,
  type AlertListResponse,
  type AlertRange,
  type AlertSeverity,
} from '@/alerts/service/alertService'

const POLL_INTERVAL_MS = 15_000

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UseAlertsParams {
  severity?: AlertSeverity
  source?: string
  range: AlertRange
  page: number
  pageSize: number
}

export interface UseAlertsResult {
  data: AlertListResponse | null
  isLoading: boolean
  isRefreshing: boolean
  error: string | null
  refresh: () => void
}

export function useAlerts({
  severity,
  source,
  range,
  page,
  pageSize,
}: UseAlertsParams): UseAlertsResult {
  const [data, setData] = useState<AlertListResponse | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const load = useCallback(
    async (signal?: AbortSignal) => {
      setIsRefreshing(true)
      try {
        const response = await alertService.list(
          { severity, source, range, page, pageSize },
          signal,
        )
        if (!mounted.current) return
        setData(response)
        setError(null)
      } catch (caught: unknown) {
        if (!mounted.current || isAbortError(caught)) return
        setError(alertErrorMessage(caught))
      } finally {
        if (mounted.current) {
          setIsLoading(false)
          setIsRefreshing(false)
        }
      }
    },
    [severity, source, range, page, pageSize],
  )

  useEffect(() => {
    const controller = new AbortController()
    setIsLoading(true)
    void load(controller.signal)
    return () => controller.abort()
  }, [load, reloadKey])

  useEffect(() => {
    const controller = new AbortController()
    const timer = window.setInterval(() => {
      void load(controller.signal)
    }, POLL_INTERVAL_MS)
    return () => {
      window.clearInterval(timer)
      controller.abort()
    }
  }, [load])

  const refresh = useCallback(() => setReloadKey((value) => value + 1), [])

  return { data, isLoading, isRefreshing, error, refresh }
}
