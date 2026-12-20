/**
 * Device list state: server-side search/pagination plus the status filter.
 *
 * Mirrors `useBranches`, except the API filters by status directly
 * (`?status=ACTIVE|INACTIVE|UNREACHABLE`), so no client-side slicing is needed.
 */

import { useCallback, useEffect, useRef, useState } from 'react'

import {
  deviceErrorMessage,
  deviceService,
  type Device,
  type DeviceStatus,
  type DeviceSummary,
} from '@/devices/service/deviceService'

export type DeviceStatusFilter = 'all' | 'active' | 'unreachable' | 'inactive'

const PAGE_SIZE = 10
// The centralized health check runs every minute; polling keeps the registry
// and its summary cards honest without a manual refresh.
const POLL_INTERVAL_MS = 15_000
const EMPTY_SUMMARY: DeviceSummary = {
  total: 0,
  active: 0,
  unreachable: 0,
  inactive: 0,
}

const STATUS_QUERY: Record<Exclude<DeviceStatusFilter, 'all'>, DeviceStatus> = {
  active: 'ACTIVE',
  unreachable: 'UNREACHABLE',
  inactive: 'INACTIVE',
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UseDevicesResult {
  devices: Device[]
  summary: DeviceSummary
  total: number
  page: number
  pageSize: number
  isLoading: boolean
  error: string | null
  search: string
  statusFilter: DeviceStatusFilter
  setSearch: (value: string) => void
  setStatusFilter: (value: DeviceStatusFilter) => void
  setPage: (value: number) => void
  refresh: () => void
}

export function useDevices(): UseDevicesResult {
  const [devices, setDevices] = useState<Device[]>([])
  const [summary, setSummary] = useState<DeviceSummary>(EMPTY_SUMMARY)
  const [total, setTotal] = useState(0)
  const [page, setPageState] = useState(1)
  const [search, setSearchValue] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<DeviceStatusFilter>('all')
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

    deviceService
      .list(
        {
          page,
          pageSize: PAGE_SIZE,
          status: statusFilter === 'all' ? undefined : STATUS_QUERY[statusFilter],
          search: debouncedSearch || undefined,
        },
        controller.signal,
      )
      .then((response) => {
        if (!active) return
        setDevices(response.items)
        setSummary(response.summary)
        setTotal(response.total)
      })
      .catch((caught: unknown) => {
        if (!active || isAbortError(caught)) return
        setError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [page, debouncedSearch, statusFilter, reloadKey])

  // Background refresh: the health task owns device status, so the list must
  // re-read it instead of waiting for an admin action.
  useEffect(() => {
    const timer = window.setInterval(() => {
      setReloadKey((key) => key + 1)
    }, POLL_INTERVAL_MS)
    return () => window.clearInterval(timer)
  }, [])

  // Returning to the tab is a strong signal that the status may have changed.
  useEffect(() => {
    const handleFocus = () => setReloadKey((key) => key + 1)
    window.addEventListener('focus', handleFocus)
    return () => window.removeEventListener('focus', handleFocus)
  }, [])

  const setSearch = useCallback((value: string) => {
    setSearchValue(value)
  }, [])

  const setPage = useCallback((value: number) => {
    setPageState(Math.max(1, value))
  }, [])

  const refresh = useCallback(() => {
    setReloadKey((key) => key + 1)
  }, [])

  return {
    devices,
    summary,
    total,
    page,
    pageSize: PAGE_SIZE,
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
