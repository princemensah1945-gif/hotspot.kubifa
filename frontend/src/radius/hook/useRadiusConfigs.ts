/** RADIUS list state with a short poll so the status badge stays current. */

import { useCallback, useEffect, useRef, useState } from 'react'

import {
  radiusErrorMessage,
  radiusService,
  type RadiusConfig,
} from '@/radius/service/radiusService'

/** The Celery probe runs every 5 minutes; polling every 15s is cheap and keeps
 * the badge responsive after a manual "Probe now". */
const POLL_INTERVAL_MS = 15_000

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UseRadiusConfigsResult {
  configs: RadiusConfig[]
  isLoading: boolean
  error: string | null
  refresh: () => void
}

export function useRadiusConfigs(): UseRadiusConfigsResult {
  const [configs, setConfigs] = useState<RadiusConfig[]>([])
  const [isLoading, setIsLoading] = useState(true)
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
    try {
      const rows = await radiusService.list(signal)
      if (!mounted.current) return
      setConfigs(rows)
      setError(null)
    } catch (caught: unknown) {
      if (!mounted.current || isAbortError(caught)) return
      setError(radiusErrorMessage(caught))
    } finally {
      if (mounted.current) setIsLoading(false)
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

  return { configs, isLoading, error, refresh }
}
