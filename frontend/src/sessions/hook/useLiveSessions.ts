/** Live session list state with a short poll so the dashboard stays current. */

import { useCallback, useEffect, useRef, useState } from 'react'

import {
  sessionErrorMessage,
  sessionService,
  type LiveSessionsResponse,
} from '@/sessions/service/sessionService'

/** Router data is cheap to read and changes quickly; 10s keeps cards live. */
const POLL_INTERVAL_MS = 10_000

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UseLiveSessionsResult {
  data: LiveSessionsResponse | null
  isLoading: boolean
  isRefreshing: boolean
  error: string | null
  refresh: () => void
}

export function useLiveSessions(): UseLiveSessionsResult {
  const [data, setData] = useState<LiveSessionsResponse | null>(null)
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

  const load = useCallback(async (signal?: AbortSignal) => {
    setIsRefreshing(true)
    try {
      const response = await sessionService.list(signal)
      if (!mounted.current) return
      setData(response)
      setError(null)
    } catch (caught: unknown) {
      if (!mounted.current || isAbortError(caught)) return
      setError(sessionErrorMessage(caught))
    } finally {
      if (mounted.current) {
        setIsLoading(false)
        setIsRefreshing(false)
      }
    }
  }, [])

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
