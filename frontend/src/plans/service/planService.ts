/**
 * Plans API (`/api/v1/plans`).
 *
 * Prices are stored in minor units (pesewas) to keep money exact; the UI
 * converts to/from a decimal string only at the form boundary.
 */

import { ApiError, apiFetch } from '@/core/api/client'

export type BillingCycle = 'HOURS' | 'DAYS'
export type PlanType = 'PAID' | 'FREE_TRIAL'
export type TrialPolicy = 'CHARGE' | 'CUT_OFF' | 'RUN_DOWN'

export interface Plan {
  id: number
  branch_id: number
  name: string
  price_minor: number
  currency: string
  billing_cycle: BillingCycle
  duration: number
  expiry_days: number
  upload_speed_mbps: number
  download_speed_mbps: number
  max_devices: number
  is_active: boolean
  plan_type: PlanType
  after_trial_policy: TrialPolicy
  trial_daily_cap: number
  trial_cooldown_hours: number
  idle_timeout_minutes: number | null
  data_limit_gb: number | null
  burst_enabled: boolean
  burst_multiplier: number | null
  burst_upload_mbps: number | null
  burst_download_mbps: number | null
  burst_threshold_upload_mbps: number | null
  burst_threshold_download_mbps: number | null
  burst_time_seconds: number | null
  fup_enabled: boolean
  fup_trigger_gb: number | null
  fup_reduced_upload_mbps: number | null
  fup_reduced_download_mbps: number | null
  created_at: string | null
  updated_at: string | null
}

export interface PlanSummary {
  total: number
  active: number
  inactive: number
}

export interface PlanListResponse {
  items: Plan[]
  total: number
  page: number
  page_size: number
  summary: PlanSummary
}

export interface PlanListParams {
  page?: number
  pageSize?: number
  activeOnly?: boolean
  branchId?: number
}

export interface PlanInput {
  branch_id: number
  name: string
  price_minor: number
  currency?: string
  billing_cycle: BillingCycle
  duration: number
  /** Legacy hard-expiry field; expiry is now always the package duration. */
  expiry_days?: number
  upload_speed_mbps: number
  download_speed_mbps: number
  max_devices: number
  is_active?: boolean
  plan_type: PlanType
  after_trial_policy?: TrialPolicy
  trial_daily_cap?: number
  trial_cooldown_hours?: number
  idle_timeout_minutes: number | null
  data_limit_gb: number | null
  burst_enabled: boolean
  burst_multiplier: number | null
  burst_upload_mbps: number | null
  burst_download_mbps: number | null
  burst_threshold_upload_mbps: number | null
  burst_threshold_download_mbps: number | null
  burst_time_seconds: number | null
  fup_enabled: boolean
  fup_trigger_gb: number | null
  fup_reduced_upload_mbps: number | null
  fup_reduced_download_mbps: number | null
}

function toQuery(params: PlanListParams): string {
  const query = new URLSearchParams()
  if (params.page !== undefined) query.set('page', String(params.page))
  if (params.pageSize !== undefined) query.set('page_size', String(params.pageSize))
  if (params.activeOnly !== undefined) query.set('active_only', String(params.activeOnly))
  if (params.branchId !== undefined) query.set('branch_id', String(params.branchId))

  const value = query.toString()
  return value ? `?${value}` : ''
}

export const planService = {
  list(params: PlanListParams = {}, signal?: AbortSignal): Promise<PlanListResponse> {
    return apiFetch<PlanListResponse>(`/plans${toQuery(params)}`, { signal })
  },

  create(input: PlanInput): Promise<Plan> {
    return apiFetch<Plan>('/plans', { method: 'POST', body: input })
  },

  update(id: number, input: Partial<PlanInput>): Promise<Plan> {
    return apiFetch<Plan>(`/plans/${id}`, { method: 'PUT', body: input })
  },

  remove(id: number): Promise<null> {
    return apiFetch<null>(`/plans/${id}`, { method: 'DELETE' })
  },
}

/** Human-friendly error text for banners and modal alerts. */
export function planErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong. Please try again.'
}

/** `1250` -> `"12.50"` (major units, no currency symbol). */
export function minorToDecimal(priceMinor: number): string {
  return (priceMinor / 100).toFixed(2)
}

/** `"12.5"` -> `1250`; returns null when the text is not a valid amount. */
export function decimalToMinor(value: string): number | null {
  const text = value.trim()
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return null
  return Math.round(Number(text) * 100)
}

/** `1250` + `"GHS"` -> `"GHS 12.50"`. */
export function formatPrice(plan: Pick<Plan, 'price_minor' | 'currency'>): string {
  return `${plan.currency} ${minorToDecimal(plan.price_minor)}`
}

/** `{ duration: 12, billing_cycle: 'HOURS' }` -> `"12 Hrs"`. */
export function formatDuration(plan: Pick<Plan, 'duration' | 'billing_cycle'>): string {
  const unit = plan.billing_cycle === 'HOURS' ? 'Hrs' : 'Days'
  return `${plan.duration} ${unit}`
}
