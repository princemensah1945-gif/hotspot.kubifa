/**
 * Vouchers API (`/api/v1/vouchers`).
 */

import { ApiError, apiFetch } from '@/core/api/client'
import { apiUrl } from '@/core/api/config'

export type VoucherStatus =
  | 'UNUSED'
  | 'LOCKED'
  | 'USED'
  | 'IN_USE'
  | 'VOID'
  | 'EXPIRED'

export interface Voucher {
  id: number
  code: string
  formatted_code: string
  hidden_username: string
  branch_id: number
  plan_id: number
  batch_id: number | null
  batch_name: string | null
  status: VoucherStatus
  mac_address: string | null
  locked_at: string | null
  used_at: string | null
  voided_at: string | null
  expires_at: string | null
  created_at: string | null
  switch_secret: string | null
  switch_secret_regenerated_at: string | null
}

export interface VoucherSummary {
  total: number
  unused: number
  locked: number
  used: number
  in_use: number
  void: number
  expired: number
}

export interface VoucherListResponse {
  items: Voucher[]
  total: number
  page: number
  page_size: number
  summary: VoucherSummary
}

export interface VoucherListParams {
  page?: number
  pageSize?: number
  planId?: number
  status?: VoucherStatus
  batchId?: number
  search?: string
}

export interface GenerateBatchInput {
  plan_id: number
  quantity: number
  batch_name?: string
}

export interface GenerateBatchResponse {
  batch_id: number
  branch_id: number
  plan_id: number
  quantity: number
  name: string | null
  created_by: string | null
  vouchers: Voucher[]
}

function toQuery(params: VoucherListParams): string {
  const query = new URLSearchParams()
  if (params.page !== undefined) query.set('page', String(params.page))
  if (params.pageSize !== undefined) query.set('page_size', String(params.pageSize))
  if (params.planId !== undefined) query.set('plan_id', String(params.planId))
  if (params.status !== undefined) query.set('status', params.status)
  if (params.batchId !== undefined) query.set('batch_id', String(params.batchId))
  if (params.search?.trim()) query.set('search', params.search.trim())

  const value = query.toString()
  return value ? `?${value}` : ''
}

export const voucherService = {
  list(
    params: VoucherListParams = {},
    signal?: AbortSignal,
  ): Promise<VoucherListResponse> {
    return apiFetch<VoucherListResponse>(`/vouchers${toQuery(params)}`, { signal })
  },

  generate(input: GenerateBatchInput): Promise<GenerateBatchResponse> {
    return apiFetch<GenerateBatchResponse>('/vouchers/generate', {
      method: 'POST',
      body: input,
    })
  },

  void(voucherId: number): Promise<Voucher> {
    return apiFetch<Voucher>(`/vouchers/${voucherId}/void`, { method: 'POST' })
  },

  regenerateSwitchSecret(voucherId: number): Promise<Voucher> {
    return apiFetch<Voucher>(
      `/vouchers/${voucherId}/regenerate-switch-secret`,
      { method: 'POST' },
    )
  },

  /** Download the filtered list as CSV (cookies travel with the navigation). */
  exportCsv(params: VoucherListParams = {}): void {
    const query = toQuery({
      planId: params.planId,
      status: params.status,
      batchId: params.batchId,
      search: params.search,
    })
    const link = document.createElement('a')
    link.href = apiUrl(`/vouchers/export${query}`)
    link.rel = 'noopener'
    document.body.appendChild(link)
    link.click()
    link.remove()
  },
}

/** Human-friendly error text for banners and modal alerts. */
export function voucherErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong. Please try again.'
}
