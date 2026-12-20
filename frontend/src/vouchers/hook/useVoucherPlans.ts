/** Full plan catalogue for voucher filters and the generate-batch dropdown. */

import { useEffect, useState } from 'react'

import { planService, type Plan } from '@/plans/service/planService'

const FETCH_SIZE = 200

export interface UseVoucherPlansResult {
  plans: Plan[]
  isLoading: boolean
}

export function useVoucherPlans(): UseVoucherPlansResult {
  const [plans, setPlans] = useState<Plan[]>([])
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    planService
      .list({ page: 1, pageSize: FETCH_SIZE }, controller.signal)
      .then((response) => {
        if (active) setPlans(response.items)
      })
      .catch(() => {
        // The page banner already surfaces API failures.
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [])

  return { plans, isLoading }
}
