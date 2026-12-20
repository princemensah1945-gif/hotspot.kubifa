/**
 * Device details data: the stored row plus live router facts (overview).
 *
 * The stored device is required; the overview is best-effort, so an unreachable
 * router still renders the header with the last known status.
 */

import { useCallback, useEffect, useState } from 'react'

import {
  deviceErrorMessage,
  deviceService,
  type Device,
  type DeviceOverview,
} from '@/devices/service/deviceService'

export interface UseDeviceDetailsResult {
  device: Device | null
  overview: DeviceOverview | null
  isLoading: boolean
  isRefreshing: boolean
  error: string | null
  overviewError: string | null
  refresh: () => void
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export function useDeviceDetails(publicId: string | null): UseDeviceDetailsResult {
  const [device, setDevice] = useState<Device | null>(null)
  const [overview, setOverview] = useState<DeviceOverview | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [overviewError, setOverviewError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    if (publicId === null) {
      setIsLoading(false)
      return
    }

    const controller = new AbortController()
    let active = true
    const firstLoad = device === null

    if (firstLoad) setIsLoading(true)
    else setIsRefreshing(true)
    setError(null)

    const load = async () => {
      try {
        // Resolve the URL-safe public id to the stored row first; the live
        // sub-resources below still address the device by its internal id.
        const response = await deviceService.getByPublicId(
          publicId,
          controller.signal,
        )
        if (!active) return
        setDevice(response)

        try {
          const live = await deviceService.overview(
            response.id,
            controller.signal,
          )
          if (!active) return
          setOverview(live)
          setOverviewError(null)
        } catch (caught: unknown) {
          if (!active || isAbortError(caught)) return
          setOverviewError(deviceErrorMessage(caught))
          // The failed call marked the device UNREACHABLE server-side; re-read
          // the row so the header pill stops showing a stale ACTIVE.
          try {
            const fresh = await deviceService.getByPublicId(
              publicId,
              controller.signal,
            )
            if (active) setDevice(fresh)
          } catch {
            // Keep the previous snapshot if even the row cannot be read.
          }
        }
      } catch (caught: unknown) {
        if (!active || isAbortError(caught)) return
        setError(deviceErrorMessage(caught))
      } finally {
        if (active) {
          setIsLoading(false)
          setIsRefreshing(false)
        }
      }
    }

    void load()

    return () => {
      active = false
      controller.abort()
    }
    // `device` is only read to decide the loading mode; not a dependency.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [publicId, reloadKey])

  const refresh = useCallback(() => {
    setReloadKey((key) => key + 1)
  }, [])

  return {
    device,
    overview,
    isLoading,
    isRefreshing,
    error,
    overviewError,
    refresh,
  }
}
