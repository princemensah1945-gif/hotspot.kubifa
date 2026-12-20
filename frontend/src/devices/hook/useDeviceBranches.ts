/** Branch options for the device form (a device always belongs to a branch). */

import { useEffect, useState } from 'react'

import { branchService, type Branch } from '@/branches/service/branchService'

const FETCH_SIZE = 200

export interface UseDeviceBranchesResult {
  branches: Branch[]
  isLoading: boolean
}

export function useDeviceBranches(): UseDeviceBranchesResult {
  const [branches, setBranches] = useState<Branch[]>([])
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    // Inactive branches are still selectable: an existing device may belong to
    // one, and the admin should not have to re-activate it to see the device.
    branchService
      .list({ page: 1, pageSize: FETCH_SIZE }, controller.signal)
      .then((response) => {
        if (active) setBranches(response.items)
      })
      .catch(() => {
        // The form shows an empty select; the page banner covers API errors.
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [])

  return { branches, isLoading }
}
