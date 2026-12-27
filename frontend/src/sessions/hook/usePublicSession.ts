/** Public session state: cookie-bound fetch, optional polling, visibility pause. */

import { useCallback, useEffect, useState } from 'react'

import {
  isSessionAuthError,
  publicSessionService,
  sessionErrorMessage,
  sessionErrorStatus,
  type CustomerSession,
} from '@/sessions/service/publicSessionService'

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UsePublicSessionOptions {
  enabled?: boolean
  /** 0 disables polling. */
  pollIntervalMs?: number
}

export interface UsePublicSessionResult {
  session: CustomerSession | null
  isLoading: boolean
  error: string | null
  errorStatus: number | null
  refresh: () => void
}

export function usePublicSession(
  macAddress: string | null = null,
  options: UsePublicSessionOptions = {},
): UsePublicSessionResult {
  const { enabled = true, pollIntervalMs = 0 } = options
  const [session, setSession] = useState<CustomerSession | null>(null)
  const [isLoading, setIsLoading] = useState(enabled)
  const [error, setError] = useState<string | null>(null)
  const [errorStatus, setErrorStatus] = useState<number | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    if (!enabled) {
      setSession(null)
      setIsLoading(false)
      setError(null)
      setErrorStatus(null)
      return
    }

    let active = true
    let timer: number | null = null
    let inFlight: AbortController | null = null
    let fatal = false

    const stopTimer = () => {
      if (timer !== null) {
        window.clearInterval(timer)
        timer = null
      }
    }

    const request = async (initial: boolean) => {
      if (!active || fatal) return
      if (!initial && document.hidden) return
      inFlight?.abort()
      const controller = new AbortController()
      inFlight = controller
      if (initial) {
        setIsLoading(true)
        setError(null)
        setErrorStatus(null)
      }
      try {
        const response = await publicSessionService.get(
          macAddress,
          controller.signal,
        )
        if (!active) return
        setSession(response)
        setError(null)
        setErrorStatus(null)
      } catch (cause: unknown) {
        if (!active || isAbortError(cause)) return
        const status = sessionErrorStatus(cause)
        setError(sessionErrorMessage(cause))
        setErrorStatus(status)
        if (initial) setSession(null)
        if (isSessionAuthError(cause)) {
          // A missing/invalid customer cookie will not fix itself by polling.
          fatal = true
          stopTimer()
        }
      } finally {
        if (active && initial) setIsLoading(false)
      }
    }

    const startTimer = () => {
      if (
        fatal ||
        pollIntervalMs <= 0 ||
        document.hidden ||
        timer !== null
      ) {
        return
      }
      timer = window.setInterval(() => {
        void request(false)
      }, pollIntervalMs)
    }

    const onVisibilityChange = () => {
      if (document.hidden) {
        stopTimer()
        return
      }
      if (fatal) return
      void request(false)
      startTimer()
    }

    void request(true)
    startTimer()
    document.addEventListener('visibilitychange', onVisibilityChange)

    return () => {
      active = false
      stopTimer()
      inFlight?.abort()
      document.removeEventListener('visibilitychange', onVisibilityChange)
    }
  }, [enabled, macAddress, pollIntervalMs, reloadKey])

  const refresh = useCallback(() => setReloadKey((value) => value + 1), [])

  return { session, isLoading, error, errorStatus, refresh }
}
