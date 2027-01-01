/** Public branch portal resolution (`/api/v1/public/branches`). */

import { ApiError, apiFetch } from '@/core/api/client'

export interface PublicBranchPortal {
  id: number
  name: string
  location: string
  timezone: string
  max_clients: number | null
  device_status: string
  branch_slug: string
  portal_key: string
  portal_token?: string
  portal_url: string
  portal_path: string
}

export const publicBranchService = {
  resolve(
    branchSlug: string,
    portalKey: string,
    signal?: AbortSignal,
  ): Promise<PublicBranchPortal> {
    const path = `/public/branches/${encodeURIComponent(branchSlug)}/${encodeURIComponent(portalKey)}`
    return apiFetch<PublicBranchPortal>(path, {
      signal,
      authRetry: false,
      notifyUnauthorized: false,
    })
  },

  /** Legacy /b/<id> redirect helper; returns the branch's new public identity. */
  resolveLegacy(branchId: number, signal?: AbortSignal): Promise<PublicBranchPortal> {
    return apiFetch<PublicBranchPortal>(`/public/branches/legacy/${branchId}`, {
      signal,
      authRetry: false,
      notifyUnauthorized: false,
    })
  },
}

export function publicBranchErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 404) return 'This hotspot portal link is not valid.'
    return error.message
  }
  return 'Could not load this hotspot portal. Please try again.'
}
