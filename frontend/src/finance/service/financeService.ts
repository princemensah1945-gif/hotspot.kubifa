/**
 * Finance API (`/api/v1/finance`).
 *
 * The ledger is read-only over HTTP: rows are created by checkout and advanced
 * by the ExpressPay webhook (or the reconciliation task). Amounts are always
 * GHS and already rendered as decimal strings by the backend.
 */

import { ApiError, apiFetch } from '@/core/api/client'

export type TransactionStatus = 'PENDING' | 'SUCCESS' | 'FAILED'

export interface FinanceTransaction {
  id: number
  express_pay_ref: string
  amount_minor: number
  amount_ghs: string
  currency: string
  status: TransactionStatus
  mac_address: string | null
  plan_id: number | null
  phone: string | null
  paid_at: string | null
  created_at: string | null
  updated_at: string | null
  fulfillment_status: 'PENDING' | 'DONE' | 'FAILED'
  voucher_id: number | null
  fulfilled_at: string | null
  fulfillment_attempts: number
  last_fulfillment_error: string | null
}

export interface FinanceMetrics {
  period: string
  period_start: string
  period_end: string
  revenue_period_ghs: string
  revenue_period_momo_ghs: string
  revenue_period_voucher_ghs: string
  revenue_week_ghs: string
  revenue_week_momo_ghs: string
  revenue_week_voucher_ghs: string
  revenue_month_ghs: string
  revenue_month_momo_ghs: string
  revenue_month_voucher_ghs: string
  failed_count: number
  failed_amount_ghs: string
  transactions_period: number
  revenue_today_ghs: string
  revenue_today_voucher_ghs: string
  transactions_today: number
  average_order_value_ghs: string
}

export type FinancePeriod = 'today' | 'week' | 'month' | 'custom'

export interface FinanceMetricsParams {
  period?: FinancePeriod
  /** `YYYY-MM-DD`, only meaningful when period is `custom`. */
  startDate?: string
  endDate?: string
}

export type VoucherResult = 'SUCCESS' | 'FAILED' | 'ALREADY_ACTIVE' | 'SWITCHED'
export type VoucherChannel = 'ONLINE' | 'MANUAL'

export interface VoucherTransaction {
  id: number
  occurred_at: string
  code: string
  plan_id: number | null
  plan_name: string | null
  mac_address: string | null
  amount_minor: number
  amount_ghs: string
  currency: string
  channel: VoucherChannel
  result: VoucherResult
  failure_reason: string | null
  payment_ref: string | null
}

export interface VoucherTransactionListResponse {
  items: VoucherTransaction[]
  total: number
  page: number
  page_size: number
}

export interface VoucherTransactionListParams {
  startDate?: string
  endDate?: string
  result?: VoucherResult
  channel?: VoucherChannel
  page?: number
  pageSize?: number
}

export type LedgerSource = 'EXPRESSPAY' | 'VOUCHER'
export type LedgerStatus =
  | 'PENDING'
  | 'SUCCESS'
  | 'FAILED'
  | 'ALREADY_ACTIVE'
  | 'SWITCHED'

/** One row of the global ledger: a MoMo payment or a voucher attempt. */
export interface LedgerEntry {
  id: string
  source: LedgerSource
  reference: string
  amount_minor: number
  amount_ghs: string
  currency: string
  status: LedgerStatus
  plan_id: number | null
  plan_name: string | null
  branch_id: number | null
  branch_name: string | null
  mac_address: string | null
  phone: string | null
  channel: VoucherChannel | null
  failure_reason: string | null
  occurred_at: string
  paid_at: string | null
}

export interface LedgerResponse {
  items: LedgerEntry[]
  total: number
  page: number
  page_size: number
}

export interface LedgerParams {
  period?: FinancePeriod
  startDate?: string
  endDate?: string
  status?: LedgerStatus
  planId?: number
  search?: string
  page?: number
  pageSize?: number
}

export interface TransactionListResponse {
  items: FinanceTransaction[]
  total: number
  page: number
  page_size: number
}

export interface TransactionListParams {
  page?: number
  pageSize?: number
  status?: TransactionStatus
  planId?: number
  startDate?: string
  endDate?: string
}

function toQuery(params: TransactionListParams): string {
  const query = new URLSearchParams()
  if (params.page !== undefined) query.set('page', String(params.page))
  if (params.pageSize !== undefined) query.set('page_size', String(params.pageSize))
  if (params.status !== undefined) query.set('status', params.status)
  if (params.planId !== undefined) query.set('plan_id', String(params.planId))
  if (params.startDate) query.set('start_date', params.startDate)
  if (params.endDate) query.set('end_date', params.endDate)

  const value = query.toString()
  return value ? `?${value}` : ''
}

export const financeService = {
  metrics(
    params: FinanceMetricsParams = {},
    signal?: AbortSignal,
  ): Promise<FinanceMetrics> {
    const query = new URLSearchParams()
    if (params.period) query.set('period', params.period)
    if (params.period === 'custom') {
      if (params.startDate) query.set('start_date', params.startDate)
      if (params.endDate) query.set('end_date', params.endDate)
    }
    const value = query.toString()
    return apiFetch<FinanceMetrics>(
      `/finance/metrics${value ? `?${value}` : ''}`,
      { signal },
    )
  },

  voucherTransactions(
    params: VoucherTransactionListParams = {},
    signal?: AbortSignal,
  ): Promise<VoucherTransactionListResponse> {
    const query = new URLSearchParams()
    if (params.startDate) query.set('start_date', params.startDate)
    if (params.endDate) query.set('end_date', params.endDate)
    if (params.result) query.set('result', params.result)
    if (params.channel) query.set('channel', params.channel)
    if (params.page !== undefined) query.set('page', String(params.page))
    if (params.pageSize !== undefined) {
      query.set('page_size', String(params.pageSize))
    }
    const value = query.toString()
    return apiFetch<VoucherTransactionListResponse>(
      `/finance/voucher-transactions${value ? `?${value}` : ''}`,
      { signal },
    )
  },

  ledger(params: LedgerParams = {}, signal?: AbortSignal): Promise<LedgerResponse> {
    const query = new URLSearchParams()
    if (params.period) query.set('period', params.period)
    if (params.period === 'custom') {
      if (params.startDate) query.set('start_date', params.startDate)
      if (params.endDate) query.set('end_date', params.endDate)
    }
    if (params.status) query.set('status', params.status)
    if (params.planId !== undefined) query.set('plan_id', String(params.planId))
    if (params.search?.trim()) query.set('search', params.search.trim())
    if (params.page !== undefined) query.set('page', String(params.page))
    if (params.pageSize !== undefined) {
      query.set('page_size', String(params.pageSize))
    }
    const value = query.toString()
    return apiFetch<LedgerResponse>(
      `/finance/ledger${value ? `?${value}` : ''}`,
      { signal },
    )
  },

  transactions(
    params: TransactionListParams = {},
    signal?: AbortSignal,
  ): Promise<TransactionListResponse> {
    return apiFetch<TransactionListResponse>(
      `/finance/transactions${toQuery(params)}`,
      { signal },
    )
  },

  transaction(id: number, signal?: AbortSignal): Promise<FinanceTransaction> {
    return apiFetch<FinanceTransaction>(`/finance/transactions/${id}`, { signal })
  },
}

/** Human-friendly error text for banners. */
export function financeErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong. Please try again.'
}

/** `2026-12-03T20:14:59Z` -> `03 Dec 2026, 20:14`. */
export function formatDateTime(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

export function formatGhs(value: string): string {
  return `GHS ${value}`
}
