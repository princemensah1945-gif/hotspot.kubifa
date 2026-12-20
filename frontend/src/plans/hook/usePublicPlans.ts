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

export function usePublicPlans(branchId: number | null): UsePublicPlansResult {
  const [plans, setPlans] = useState<PublicPlan[]>([])
  const [isLoading, setIsLoading] = useState(branchId !== null)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    // The root (owner) portal has no branch: nothing to fetch, no error state.
    if (branchId === null) {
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
      .listForBranch(branchId, controller.signal)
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
  }, [branchId, reloadKey])

  const refresh = useCallback(() => setReloadKey((value) => value + 1), [])

  return { plans, isLoading, error, refresh }
}
