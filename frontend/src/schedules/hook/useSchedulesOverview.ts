/** Poll the read-only Schedules & Logs overview every 15 seconds. */

import { useCallback, useEffect, useRef, useState } from 'react'

import {
  scheduleErrorMessage,
  scheduleService,
  type SchedulesOverview,
  type TaskRunStatus,
} from '@/schedules/service/scheduleService'

const POLL_INTERVAL_MS = 15_000

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UseSchedulesOverviewResult {
  data: SchedulesOverview | null
  isLoading: boolean
  error: string | null
  refresh: () => Promise<void>
}

export function useSchedulesOverview(
  statusFilter: TaskRunStatus | null = null,
): UseSchedulesOverviewResult {
  const [data, setData] = useState<SchedulesOverview | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const response = await scheduleService.overview(
        statusFilter ? { status: statusFilter } : {},
        signal,
      )
      if (!mounted.current) return
      setData(response)
      setError(null)
    } catch (caught: unknown) {
      if (!mounted.current || isAbortError(caught)) return
      setError(scheduleErrorMessage(caught))
    } finally {
      if (mounted.current) setIsLoading(false)
    }
  }, [statusFilter])

  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [load])

  useEffect(() => {
    let timer: number | null = null
    let controller: AbortController | null = null

    const stop = () => {
      if (timer !== null) {
        window.clearInterval(timer)
        timer = null
      }
    }

    const poll = () => {
      if (document.visibilityState === 'hidden') return
      controller?.abort()
      controller = new AbortController()
      void load(controller.signal)
    }

    const start = () => {
      if (timer === null) {
        timer = window.setInterval(poll, POLL_INTERVAL_MS)
      }
    }

    const handleVisibility = () => {
      if (document.visibilityState === 'hidden') {
        stop()
        controller?.abort()
      } else {
        start()
        poll()
      }
    }

    if (document.visibilityState !== 'hidden') start()
    document.addEventListener('visibilitychange', handleVisibility)

    return () => {
      stop()
      controller?.abort()
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  }, [load])

  const refresh = useCallback(async () => {
    setIsLoading(true)
    await load()
  }, [load])

  return { data, isLoading, error, refresh }
}
