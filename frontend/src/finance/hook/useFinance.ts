/** Finance dashboard state: metrics + the paginated global ledger. */

import { useCallback, useEffect, useState } from 'react'

import {
  financeErrorMessage,
  financeService,
  type FinanceMetrics,
  type FinancePeriod,
  type LedgerEntry,
  type LedgerStatus,
} from '@/finance/service/financeService'

const PAGE_SIZE = 10

const EMPTY_METRICS: FinanceMetrics = {
  period: 'today',
  period_start: '',
  period_end: '',
  revenue_period_ghs: '0.00',
  revenue_period_momo_ghs: '0.00',
  revenue_period_voucher_ghs: '0.00',
  revenue_week_ghs: '0.00',
  revenue_week_momo_ghs: '0.00',
  revenue_week_voucher_ghs: '0.00',
  revenue_month_ghs: '0.00',
  revenue_month_momo_ghs: '0.00',
  revenue_month_voucher_ghs: '0.00',
  failed_count: 0,
  failed_amount_ghs: '0.00',
  transactions_period: 0,
  revenue_today_ghs: '0.00',
  revenue_today_voucher_ghs: '0.00',
  transactions_today: 0,
  average_order_value_ghs: '0.00',
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface FinanceFilters {
  /** Ledger status filter; `undefined` shows every row. */
  status?: LedgerStatus
  planId?: number
  period?: FinancePeriod
  /** `YYYY-MM-DD` - only used when period is `custom`. */
  startDate?: string
  endDate?: string
  /** Matches reference, MAC, plan, branch or customer phone. */
  search?: string
}

export interface UseFinanceResult {
  entries: LedgerEntry[]
  metrics: FinanceMetrics
  total: number
  page: number
  pageSize: number
  isLoading: boolean
  error: string | null
  setPage: (value: number) => void
  refresh: () => void
}

export function useFinance(filters: FinanceFilters): UseFinanceResult {
  const [entries, setEntries] = useState<LedgerEntry[]>([])
  const [metrics, setMetrics] = useState<FinanceMetrics>(EMPTY_METRICS)
  const [total, setTotal] = useState(0)
  const [page, setPageState] = useState(1)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  const {
    status,
    planId,
    period = 'today',
    startDate = '',
    endDate = '',
    search,
  } = filters
  const trimmedSearch = search?.trim() || undefined

  // A new filter or search always starts on page 1.
  useEffect(() => {
    setPageState(1)
  }, [status, planId, period, startDate, endDate, trimmedSearch])

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    Promise.all([
      financeService.ledger(
        {
          page,
          pageSize: PAGE_SIZE,
          period,
          startDate: startDate || undefined,
          endDate: endDate || undefined,
          status,
          planId,
          search: trimmedSearch,
        },
        controller.signal,
      ),
      financeService.metrics(
        { period, startDate: startDate || undefined, endDate: endDate || undefined },
        controller.signal,
      ),
    ])
      .then(([ledgerResult, metricsResult]) => {
        if (!active) return
        setEntries(ledgerResult.items)
        setTotal(ledgerResult.total)
        setMetrics(metricsResult)
      })
      .catch((caught: unknown) => {
        if (!active || isAbortError(caught)) return
        setError(financeErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [page, status, planId, period, startDate, endDate, trimmedSearch, reloadKey])

  const setPage = useCallback((value: number) => {
    setPageState(Math.max(1, value))
  }, [])

  const refresh = useCallback(() => {
    setReloadKey((key) => key + 1)
  }, [])

  return {
    entries,
    metrics,
    total,
    page,
    pageSize: PAGE_SIZE,
    isLoading,
    error,
    setPage,
    refresh,
  }
}

