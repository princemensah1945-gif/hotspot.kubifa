/** VPN peer list: polled every 15s so handshake ages stay honest. */

import { useCallback, useEffect, useState } from 'react'

import { vpnErrorMessage, vpnService, type VpnPeer } from '@/vpn/service/vpnService'

const POLL_MS = 15_000

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UseVpnPeersResult {
  peers: VpnPeer[]
  isLoading: boolean
  error: string | null
  refresh: () => void
}

export function useVpnPeers(): UseVpnPeersResult {
  const [peers, setPeers] = useState<VpnPeer[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    const load = (showSpinner: boolean) => {
      if (showSpinner) setIsLoading(true)
      vpnService
        .list(controller.signal)
        .then((rows) => {
          if (!active) return
          setPeers(rows)
          setError(null)
        })
        .catch((cause: unknown) => {
          if (!active || isAbortError(cause)) return
          setError(vpnErrorMessage(cause))
        })
        .finally(() => {
          if (active) setIsLoading(false)
        })
    }

    load(true)
    const timer = window.setInterval(() => load(false), POLL_MS)

    return () => {
      active = false
      controller.abort()
      window.clearInterval(timer)
    }
  }, [reloadKey])

  const refresh = useCallback(() => setReloadKey((value) => value + 1), [])

  return { peers, isLoading, error, refresh }
}
