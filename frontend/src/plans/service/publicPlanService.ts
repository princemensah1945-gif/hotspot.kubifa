/**
 * Public portal API (`/api/v1/public/plans`).
 *
 * This is the unauthenticated catalogue a hotspot customer sees. There is no
 * cookie session behind it, so a 401 must never trigger the admin refresh /
 * redirect dance: both `authRetry` and `notifyUnauthorized` are disabled.
 *
 * Prices are stored in minor units (pesewas) so money stays exact; the UI
 * converts to a decimal string only when rendering.
 */

import { ApiError, apiFetch } from '@/core/api/client'

export type PublicBillingCycle = 'HOURS' | 'DAYS'

export interface PublicPlan {
  id: number
  branch_id: number
  name: string
  price_minor: number
  currency: string
  billing_cycle: PublicBillingCycle
  duration: number
  upload_speed_mbps: number
  download_speed_mbps: number
  max_devices: number
}

export interface PublicPlanListResponse {
  items: PublicPlan[]
  total: number
  page: number
  page_size: number
}

export interface PurchaseRequest {
  plan_id: number
  mac_address: string
  phone?: string
}

export interface PurchaseResponse {
  /** ExpressPay hosted checkout page; the browser is sent here. */
  checkout_url: string
  reference: string
}

export const publicPlanService = {
  /** Active plans of ONE branch - the branch portal's entire catalogue. */
  listForBranch(branchId: number, signal?: AbortSignal): Promise<PublicPlanListResponse> {
    const query = new URLSearchParams({
      branch_id: String(branchId),
      page: '1',
      page_size: '50',
    })

    return apiFetch<PublicPlanListResponse>(`/public/plans?${query.toString()}`, {
      signal,
      authRetry: false,
      notifyUnauthorized: false,
    })
  },

  /** Start checkout: the plan is reserved and ExpressPay returns a hosted URL. */
  purchase(input: PurchaseRequest): Promise<PurchaseResponse> {
    return apiFetch<PurchaseResponse>('/public/purchase', {
      method: 'POST',
      body: input,
      authRetry: false,
      notifyUnauthorized: false,
    })
  },
}

/** Human-friendly error text for the portal banner. */
export function publicPlanErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Could not load the plans for this branch. Please try again.'
}

/** Human-friendly error text when checkout cannot be started. */
export function purchaseErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Could not start the payment. Please try again.'
}

/** `1250` -> `"GHS 12.50"`. */
export function formatPrice(priceMinor: number, currency: string): string {
  return `${currency} ${(priceMinor / 100).toFixed(2)}`
}

/** `{ duration: 3, billing_cycle: 'DAYS' }` -> `"3 days"`. */
export function formatDuration(plan: PublicPlan): string {
  const unit = plan.billing_cycle === 'HOURS' ? 'hour' : 'day'
  return `${plan.duration} ${plan.duration === 1 ? unit : `${unit}s`}`
}
