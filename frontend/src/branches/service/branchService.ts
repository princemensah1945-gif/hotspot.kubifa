/**
 * Branches API (`/api/v1/branches`).
 *
 * Every call uses the shared cookie-based `apiFetch`, so the admin session is
 * handled by the backend and never touches JavaScript.
 */

import { ApiError, apiFetch } from '@/core/api/client'

export type BranchDeviceStatus = 'ACTIVE' | 'INACTIVE' | 'UNREACHABLE' | 'UNKNOWN'

export interface Branch {
  id: number
  name: string
  location: string
  timezone: string
  /** Hotspot/VLAN IPv4 CIDRs auto-detected from the branch router. */
  hotspot_subnets: string[]
  device_ip: string | null
  max_clients: number | null
  upload_capacity_mbps: number | null
  download_capacity_mbps: number | null
  /** Per-user PCQ caps in Mbps (0 = equal dynamic sharing, no per-user cap). */
  pcq_download_rate: number
  pcq_upload_rate: number
  /** Total PCQ buffer in KiB (50 KiB x expected concurrent users). */
  pcq_total_limit_kib: number
  device_status: BranchDeviceStatus
  is_active: boolean
  /** Public portal path identity: /<branch_slug>/<portal_key>. */
  branch_slug: string
  portal_key: string
  /** Alias of portal_key used by some API consumers. */
  portal_token?: string
  portal_url: string
  created_at: string | null
  updated_at: string | null
  /** Devices currently connected on the branch router (same count as the
   * dashboard Capacity card; 0 while the session snapshot is unavailable). */
  active_sessions?: number
  /** FREE_TRIAL plan projection; UNKNOWN when the branch has no trial plan. */
  free_trial_status: 'ACTIVE' | 'INACTIVE' | 'UNKNOWN'
  free_trial_claims: number | null
  free_trial_daily_cap: number | null
}

export interface BranchSummary {
  total: number
  active: number
  inactive: number
}

export interface BranchListResponse {
  items: Branch[]
  total: number
  page: number
  page_size: number
  summary: BranchSummary
}

export interface BranchListParams {
  page?: number
  pageSize?: number
  activeOnly?: boolean
  search?: string
}

export interface BranchInput {
  name: string
  location: string
  timezone?: string
  upload_capacity_mbps?: number | null
  download_capacity_mbps?: number | null
  pcq_download_rate?: number
  pcq_upload_rate?: number
  pcq_total_limit_kib?: number
  is_active?: boolean
}

function toQuery(params: BranchListParams): string {
  const query = new URLSearchParams()
  if (params.page !== undefined) query.set('page', String(params.page))
  if (params.pageSize !== undefined) query.set('page_size', String(params.pageSize))
  if (params.activeOnly !== undefined) query.set('active_only', String(params.activeOnly))
  if (params.search) query.set('search', params.search)

  const value = query.toString()
  return value ? `?${value}` : ''
}

export const branchService = {
  list(params: BranchListParams = {}, signal?: AbortSignal): Promise<BranchListResponse> {
    return apiFetch<BranchListResponse>(`/branches${toQuery(params)}`, { signal })
  },

  get(id: number): Promise<Branch> {
    return apiFetch<Branch>(`/branches/${id}`)
  },

  create(input: BranchInput): Promise<Branch> {
    return apiFetch<Branch>('/branches', { method: 'POST', body: input })
  },

  update(id: number, input: Partial<BranchInput>): Promise<Branch> {
    return apiFetch<Branch>(`/branches/${id}`, { method: 'PUT', body: input })
  },

  remove(id: number): Promise<null> {
    return apiFetch<null>(`/branches/${id}`, { method: 'DELETE' })
  },

  regeneratePortalKey(id: number): Promise<Branch> {
    return apiFetch<Branch>(`/branches/${id}/portal-key/regenerate`, {
      method: 'POST',
    })
  },
}

/** Human-friendly error text for banners and modal alerts. */
export function branchErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong. Please try again.'
}
