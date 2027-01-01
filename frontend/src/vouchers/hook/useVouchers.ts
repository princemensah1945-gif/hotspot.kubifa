/** Voucher list state: server-side pagination + plan/status filters. */

import { useCallback, useEffect, useState } from 'react'

import {
  voucherErrorMessage,
  voucherService,
  type Voucher,
  type VoucherStatus,
  type VoucherSummary,
} from '@/vouchers/service/voucherService'

const PAGE_SIZE = 10

const EMPTY_SUMMARY: VoucherSummary = {
  total: 0,
  unused: 0,
  locked: 0,
  used: 0,
  in_use: 0,
  void: 0,
  expired: 0,
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface VoucherFilters {
  planId?: number
  status?: VoucherStatus
  search?: string
}

export interface UseVouchersResult {
  vouchers: Voucher[]
  summary: VoucherSummary
  total: number
  page: number
  pageSize: number
  isLoading: boolean
  error: string | null
  setPage: (value: number) => void
  refresh: () => void
}

export function useVouchers(filters: VoucherFilters): UseVouchersResult {
  const [vouchers, setVouchers] = useState<Voucher[]>([])
  const [summary, setSummary] = useState<VoucherSummary>(EMPTY_SUMMARY)
  const [total, setTotal] = useState(0)
  const [page, setPageState] = useState(1)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  const { planId, status, search } = filters
  const trimmedSearch = search?.trim() || undefined

  // A new filter or search always starts on page 1.
  useEffect(() => {
    setPageState(1)
  }, [planId, status, trimmedSearch])

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    voucherService
      .list(
        { page, pageSize: PAGE_SIZE, planId, status, search: trimmedSearch },
        controller.signal,
      )
      .then((response) => {
        if (!active) return
        setVouchers(response.items)
        setTotal(response.total)
        setSummary(response.summary)
      })
      .catch((caught: unknown) => {
        if (!active || isAbortError(caught)) return
        setError(voucherErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [page, planId, status, trimmedSearch, reloadKey])

  const setPage = useCallback((value: number) => {
    setPageState(Math.max(1, value))
  }, [])

  const refresh = useCallback(() => {
    setReloadKey((key) => key + 1)
  }, [])

  return {
    vouchers,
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
