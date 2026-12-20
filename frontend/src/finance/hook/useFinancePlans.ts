/** Plan catalogue for finance filters and plan-name labels. */

import { useEffect, useState } from 'react'

import { planService, type Plan } from '@/plans/service/planService'

const FETCH_SIZE = 200

export function useFinancePlans(): Plan[] {
  const [plans, setPlans] = useState<Plan[]>([])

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

    return () => {
      active = false
      controller.abort()
    }
  }, [])

  return plans
}
