/**
 * Public voucher API (`/api/v1/public/redeem`).
 *
 * Called from the branch portal, before the browser posts to the router's
 * `/login`. Redemption claims the code and provisions the customer's MAC in
 * FreeRADIUS, so the router login that follows actually authenticates.
 *
 * No admin cookies are involved: a 401 must never trigger the refresh /
 * redirect dance.
 */

import { ApiError, apiFetch } from '@/core/api/client'

export interface PortalContextRequest {
  branch_id: number
  mac_address: string
}

export interface PortalContextResponse {
  portal_token: string
  branch_id: number
  mac_address: string
  expires_in: number
}

export interface RedeemRequest {
  voucher_code: string
  portal_token: string
  /** Only needed by free-trial plans; voucher-card redemption omits it. */
  phone?: string
}

export interface RedeemResponse {
  voucher_code: string
  plan_id: number
  status: string
  expires_at: string | null
  handoff_token: string | null
  message: string
}

export interface HandoffRequest {
  voucher_code: string
  handoff_token: string
}

export interface HandoffResponse {
  username: string
  password: string
  router_login_url: string | null
  status_token?: string | null
}

export interface PaymentStatusResponse {
  status: 'pending' | 'paid' | 'failed' | string
  voucher_code: string | null
  expires_at: string | null
  handoff_token: string | null
  message: string | null
}

export const publicVoucherService = {
  portalContext(
    input: PortalContextRequest,
    signal?: AbortSignal,
  ): Promise<PortalContextResponse> {
    return apiFetch<PortalContextResponse>('/public/portal/context', {
      method: 'POST',
      body: input,
      signal,
      authRetry: false,
      notifyUnauthorized: false,
    })
  },

  redeem(input: RedeemRequest): Promise<RedeemResponse> {
    return apiFetch<RedeemResponse>('/public/redeem', {
      method: 'POST',
      body: input,
      authRetry: false,
      notifyUnauthorized: false,
    })
  },

  handoff(input: HandoffRequest): Promise<HandoffResponse> {
    return apiFetch<HandoffResponse>('/public/handoff', {
      method: 'POST',
      body: input,
      authRetry: false,
      notifyUnauthorized: false,
    })
  },

  paymentStatus(
    paymentRef: string,
    paymentToken: string,
    signal?: AbortSignal,
  ): Promise<PaymentStatusResponse> {
    const query = new URLSearchParams({
      payment_ref: paymentRef,
      payment_token: paymentToken,
    })
    return apiFetch<PaymentStatusResponse>(
      `/public/payment/status?${query.toString()}`,
      { signal, authRetry: false, notifyUnauthorized: false },
    )
  },
}

/** Human-friendly error text for the voucher card banner. */
export function redeemErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Could not activate this voucher. Check the code and try again.'
}

/**
 * Fallback lock used when the backend does not send its own cooldown. The
 * server value (`PUBLIC_REDEEM_COOLDOWN_SECONDS`, default 300s) always wins.
 */
export const DEFAULT_REDEEM_COOLDOWN_SECONDS = 300

/**
 * Seconds the Activate button must stay disabled after a 429.
 *
 * Returns `null` for every other failure so the caller keeps its normal error
 * path (wrong code, already used, network down) instead of locking the card.
 */
export function redeemCooldownSeconds(error: unknown): number | null {
  if (!(error instanceof ApiError) || error.status !== 429) return null

  const raw = error.details['cooldown_seconds']
  const fromBody =
    typeof raw === 'number' ? raw : typeof raw === 'string' ? Number(raw) : NaN
  if (Number.isFinite(fromBody) && fromBody > 0) return Math.ceil(fromBody)

  // Older backends only send Retry-After (the sliding window, not the lock).
  if (error.retryAfter && error.retryAfter > 0) return error.retryAfter

  return DEFAULT_REDEEM_COOLDOWN_SECONDS
}
