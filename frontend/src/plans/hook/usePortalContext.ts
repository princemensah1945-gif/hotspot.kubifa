import { useEffect, useState } from 'react'

import { publicVoucherService } from '@/vouchers/service/publicVoucherService'

interface PortalContextState {
  portalToken: string | null
  macAddress: string | null
  isLoading: boolean
  error: string | null
}

const EMPTY: PortalContextState = {
  portalToken: null,
  macAddress: null,
  isLoading: false,
  error: null,
}

/**
 * Exchange the router-provided MAC hint for a server-verified, signed
 * branch/MAC/client context token. Public purchase/redeem endpoints only accept
 * that token; raw query-string MAC values are never submitted as proof.
 */
export function usePortalContext(
  branchId: number | null,
  macHint: string,
): PortalContextState {
  const [state, setState] = useState<PortalContextState>(EMPTY)

  useEffect(() => {
    if (!branchId || !macHint.trim()) {
      setState(EMPTY)
      return
    }

    const controller = new AbortController()
    setState({ ...EMPTY, isLoading: true })

    publicVoucherService
      .portalContext(
        { branch_id: branchId, mac_address: macHint.trim() },
        controller.signal,
      )
      .then((context) => {
        if (controller.signal.aborted) return
        setState({
          portalToken: context.portal_token,
          macAddress: context.mac_address,
          isLoading: false,
          error: null,
        })
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        setState({
          portalToken: null,
          macAddress: null,
          isLoading: false,
          error:
            cause instanceof Error
              ? cause.message
              : 'Could not verify this device on the hotspot.',
        })
      })

    return () => controller.abort()
  }, [branchId, macHint])

  return state
}
