/** Plan list state: server-side pagination + manual refresh. */

import { useCallback, useEffect, useState } from 'react'

import {
  planErrorMessage,
  planService,
  type Plan,
  type PlanSummary,
} from '@/plans/service/planService'

const PAGE_SIZE = 10

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UsePlansResult {
  plans: Plan[]
  summary: PlanSummary
  total: number
  page: number
  pageSize: number
  isLoading: boolean
  error: string | null
  setPage: (value: number) => void
  refresh: () => void
}

const EMPTY_SUMMARY: PlanSummary = { total: 0, active: 0, inactive: 0 }

export function usePlans(): UsePlansResult {
  const [plans, setPlans] = useState<Plan[]>([])
  const [summary, setSummary] = useState<PlanSummary>(EMPTY_SUMMARY)
  const [total, setTotal] = useState(0)
  const [page, setPageState] = useState(1)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    planService
      .list({ page, pageSize: PAGE_SIZE }, controller.signal)
      .then((response) => {
        if (!active) return
        setPlans(response.items)
        setTotal(response.total)
        setSummary(response.summary)
      })
      .catch((caught: unknown) => {
        if (!active || isAbortError(caught)) return
        setError(planErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [page, reloadKey])

  const setPage = useCallback((value: number) => {
    setPageState(Math.max(1, value))
  }, [])

  const refresh = useCallback(() => {
    setReloadKey((key) => key + 1)
  }, [])

  return {
    plans,
    summary,
    total,
    page,
    pageSize: PAGE_SIZE,
    isLoading,
    error,
    setPage,
    refresh,
  }
}
