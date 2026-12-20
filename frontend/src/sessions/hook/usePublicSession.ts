/** Public session state: one request per MAC, abort on unmount. */

import { useCallback, useEffect, useState } from 'react'

import {
  publicSessionService,
  sessionErrorMessage,
  type CustomerSession,
} from '@/sessions/service/publicSessionService'

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UsePublicSessionResult {
  session: CustomerSession | null
  isLoading: boolean
  error: string | null
  refresh: () => void
}

export function usePublicSession(macAddress: string | null): UsePublicSessionResult {
  const [session, setSession] = useState<CustomerSession | null>(null)
  const [isLoading, setIsLoading] = useState(macAddress !== null)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    // No MAC in the URL: the visitor is not on the hotspot.
    if (macAddress === null) {
      setSession(null)
      setIsLoading(false)
      setError(null)
      return
    }

    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    publicSessionService
      .get(macAddress, controller.signal)
      .then((response) => {
        if (active) setSession(response)
      })
      .catch((cause: unknown) => {
        if (!active || isAbortError(cause)) return
        setSession(null)
        setError(sessionErrorMessage(cause))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [macAddress, reloadKey])

  const refresh = useCallback(() => setReloadKey((value) => value + 1), [])

  return { session, isLoading, error, refresh }
}
