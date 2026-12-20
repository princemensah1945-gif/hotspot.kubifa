/** Voucher redemption attempts for the selected Finance period. */

import { useCallback, useEffect, useState } from 'react'

import {
  financeErrorMessage,
  financeService,
  type FinancePeriod,
  type VoucherResult,
  type VoucherTransaction,
} from '@/finance/service/financeService'

const PAGE_SIZE = 20

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

function dateOnly(value: Date): string {
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`
}

/** `YYYY-MM-DD` bounds for the API (inclusive start/end). */
function periodDates(
  period: FinancePeriod,
  customStart: string,
  customEnd: string,
): { start: string; end: string } {
  if (period === 'custom' && customStart) {
    return { start: customStart, end: customEnd || customStart }
  }
  const now = new Date()
  if (period === 'month') {
    return {
      start: dateOnly(new Date(now.getFullYear(), now.getMonth(), 1)),
      end: dateOnly(now),
    }
  }
  if (period === 'week') {
    const weekday = (now.getDay() + 6) % 7 // Monday = 0
    return {
      start: dateOnly(
        new Date(now.getFullYear(), now.getMonth(), now.getDate() - weekday),
      ),
      end: dateOnly(now),
    }
  }
  return { start: dateOnly(now), end: dateOnly(now) }
}

export interface VoucherActivityFilters {
  period: FinancePeriod
  startDate?: string
  endDate?: string
  result?: VoucherResult
}

export interface UseVoucherActivityResult {
  items: VoucherTransaction[]
  total: number
  isLoading: boolean
  error: string | null
  refresh: () => void
}

export function useVoucherActivity(
  filters: VoucherActivityFilters,
): UseVoucherActivityResult {
  const { period, startDate = '', endDate = '', result } = filters
  const [items, setItems] = useState<VoucherTransaction[]>([])
  const [total, setTotal] = useState(0)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  const { start, end } = periodDates(period, startDate, endDate)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    financeService
      .voucherTransactions(
        {
          startDate: start,
          endDate: end,
          result,
          page: 1,
          pageSize: PAGE_SIZE,
        },
        controller.signal,
      )
      .then((response) => {
        if (!active) return
        setItems(response.items)
        setTotal(response.total)
      })
      .catch((caught: unknown) => {
        if (!active) return
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        setError(financeErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [start, end, result, reloadKey])

  const refresh = useCallback(() => setReloadKey((key) => key + 1), [])

  return { items, total, isLoading, error, refresh }
}
