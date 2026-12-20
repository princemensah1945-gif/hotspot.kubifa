/** Active branches for the plan form dropdown and branch-name labels. */

import { useEffect, useState } from 'react'

import { branchService, type Branch } from '@/branches/service/branchService'

const FETCH_SIZE = 200

export interface UsePlanBranchesResult {
  branches: Branch[]
  isLoading: boolean
}

export function usePlanBranches(): UsePlanBranchesResult {
  const [branches, setBranches] = useState<Branch[]>([])
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    branchService
      .list({ page: 1, pageSize: FETCH_SIZE, activeOnly: true }, controller.signal)
      .then((response) => {
        if (active) setBranches(response.items)
      })
      .catch(() => {
        // The form simply shows no options; the page banner covers API errors.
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
