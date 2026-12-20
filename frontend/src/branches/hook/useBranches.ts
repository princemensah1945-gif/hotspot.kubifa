/**
 * Branch list state: server-side search/pagination, a debounced search box and
 * the All/Active/Inactive filter.
 */

import { useCallback, useEffect, useRef, useState } from 'react'

import {
  branchErrorMessage,
  branchService,
  type Branch,
  type BranchSummary,
} from '@/branches/service/branchService'

export type BranchStatusFilter = 'all' | 'active' | 'inactive'

const PAGE_SIZE = 10
const INACTIVE_FETCH_SIZE = 200

const EMPTY_SUMMARY: BranchSummary = { total: 0, active: 0, inactive: 0 }

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UseBranchesResult {
  branches: Branch[]
  summary: BranchSummary
  total: number
  page: number
  pageSize: number
  isLoading: boolean
  error: string | null
  search: string
  statusFilter: BranchStatusFilter
  setSearch: (value: string) => void
  setStatusFilter: (value: BranchStatusFilter) => void
  setPage: (value: number) => void
  refresh: () => void
}

export function useBranches(): UseBranchesResult {
  const [branches, setBranches] = useState<Branch[]>([])
  const [summary, setSummary] = useState<BranchSummary>(EMPTY_SUMMARY)
  const [total, setTotal] = useState(0)
  const [page, setPageState] = useState(1)
  const [search, setSearchValue] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<BranchStatusFilter>('all')
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  // Search hits the API at most once per pause in typing.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim())
    }, 350)
    return () => window.clearTimeout(timer)
  }, [search])

  // A new query always starts on page 1.
  useEffect(() => {
    setPageState(1)
  }, [debouncedSearch, statusFilter])

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    const inactiveOnly = statusFilter === 'inactive'

    branchService
      .list(
        {
          // The API has no "inactive" filter, so fetch a wide page and filter
          // locally. Branch counts are small; this keeps the contract tidy.
          page: inactiveOnly ? 1 : page,
          pageSize: inactiveOnly ? INACTIVE_FETCH_SIZE : PAGE_SIZE,
          activeOnly: statusFilter === 'active',
          search: debouncedSearch || undefined,
        },
        controller.signal,
      )
      .then((response) => {
        if (!active) return
        const items = inactiveOnly
          ? response.items.filter((branch) => !branch.is_active)
          : response.items
        const pagedItems = inactiveOnly
          ? items.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)
          : items

        setBranches(pagedItems)
        setSummary(response.summary)
        setTotal(inactiveOnly ? items.length : response.total)
      })
      .catch((caught: unknown) => {
        if (!active || isAbortError(caught)) return
        setError(branchErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [page, debouncedSearch, statusFilter, reloadKey])

  const setSearch = useCallback((value: string) => {
    setSearchValue(value)
  }, [])

  const setPage = useCallback((value: number) => {
    setPageState(Math.max(1, value))
  }, [])

  const refresh = useCallback(() => {
    setReloadKey((key) => key + 1)
  }, [])

  const pageSize = PAGE_SIZE

  return {
    branches,
    summary,
    total,
    page,
    pageSize,
    isLoading,
    error,
    search,
    statusFilter,
    setSearch,
    setStatusFilter,
    setPage,
    refresh,
  }
}
