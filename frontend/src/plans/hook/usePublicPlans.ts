/** Public branch catalogue state: one request per branch, abort on unmount. */

import { useCallback, useEffect, useState } from 'react'

import {
  publicPlanErrorMessage,
  publicPlanService,
  type PublicPlan,
} from '@/plans/service/publicPlanService'

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UsePublicPlansResult {
  plans: PublicPlan[]
  isLoading: boolean
  error: string | null
  refresh: () => void
}

export function usePublicPlans(
  branchSlug: string | null,
  portalKey: string | null,
): UsePublicPlansResult {
  const [plans, setPlans] = useState<PublicPlan[]>([])
  const [isLoading, setIsLoading] = useState(Boolean(branchSlug && portalKey))
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    // The root (owner) portal has no branch: nothing to fetch, no error state.
    if (!branchSlug || !portalKey) {
      setPlans([])
      setIsLoading(false)
      setError(null)
      return
    }

    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    publicPlanService
      .listForPortal(branchSlug, portalKey, controller.signal)
      .then((response) => {
        if (!active) return
        setPlans(response.items)
      })
      .catch((cause: unknown) => {
        if (!active || isAbortError(cause)) return
        setPlans([])
        setError(publicPlanErrorMessage(cause))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [branchSlug, portalKey, reloadKey])

  const refresh = useCallback(() => setReloadKey((value) => value + 1), [])

  return { plans, isLoading, error, refresh }
}
