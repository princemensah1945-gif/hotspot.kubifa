import { useEffect, useState } from 'react'

import { publicVoucherService } from '@/vouchers/service/publicVoucherService'

interface PortalContextState {
  portalToken: string | null
  branchId: number | null
  branchSlug: string | null
  portalKey: string | null
  macAddress: string | null
  isLoading: boolean
  error: string | null
}

const EMPTY: PortalContextState = {
  portalToken: null,
  branchId: null,
  branchSlug: null,
  portalKey: null,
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
  branchSlug: string | null,
  portalKey: string | null,
  macHint: string,
): PortalContextState {
  const [state, setState] = useState<PortalContextState>(EMPTY)

  useEffect(() => {
    if (!branchSlug || !portalKey) {
      setState(EMPTY)
      return
    }

    const controller = new AbortController()
    setState({ ...EMPTY, isLoading: true })
    const cleanedMac = macHint.trim()

    publicVoucherService
      .portalContext(
        {
          branch_slug: branchSlug,
          portal_key: portalKey,
          ...(cleanedMac ? { mac_address: cleanedMac } : {}),
        },
        controller.signal,
      )
      .then((context) => {
        if (controller.signal.aborted) return
        setState({
          portalToken: context.portal_token,
          branchId: context.branch_id,
          branchSlug: context.branch_slug || branchSlug,
          portalKey: context.portal_key || portalKey,
          macAddress: context.mac_address,
          isLoading: false,
          error: null,
        })
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        setState({
          ...EMPTY,
          isLoading: false,
          error:
            cause instanceof Error
              ? cause.message
              : 'Could not verify this device on the hotspot.',
        })
      })

    return () => controller.abort()
  }, [branchSlug, portalKey, macHint])

  return state
}
