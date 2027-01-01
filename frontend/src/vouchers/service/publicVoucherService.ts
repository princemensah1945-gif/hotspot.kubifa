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
  branch_slug: string
  portal_key: string
  /** Optional when the customer-session cookie identifies the device. */
  mac_address?: string
}

export interface PortalContextResponse {
  portal_token: string
  branch_id: number
  branch_slug: string
  portal_key: string
  mac_address: string
  expires_in: number
}

export interface RedeemRequest {
  voucher_code: string
  portal_token: string
  branch_slug?: string
  portal_key?: string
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

export interface SwitchDeviceRequest {
  voucher_code: string
  switch_secret: string
  portal_token: string
  branch_slug?: string
  portal_key?: string
}

export interface SwitchDeviceResponse {
  status: 'switched' | string
  expires_at: string | null
  handoff_token: string | null
  switched_devices: string[]
  cooldown_seconds: number
}

export interface SwitchRequiredInfo {
  code: string
  message: string
  maxDevices: number
  activeDevices: number
  cooldownSeconds: number
}

export interface HandoffRequest {
  voucher_code: string
  handoff_token: string
  branch_slug?: string
  portal_key?: string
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

  switchDevice(input: SwitchDeviceRequest): Promise<SwitchDeviceResponse> {
    return apiFetch<SwitchDeviceResponse>('/public/voucher/switch', {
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

function numberFromDetails(
  details: Record<string, unknown>,
  key: string,
): number {
  const raw = details[key]
  const value =
    typeof raw === 'number' ? raw : typeof raw === 'string' ? Number(raw) : NaN
  return Number.isFinite(value) ? value : 0
}

/** Structured info when normal redeem says the voucher needs an explicit switch. */
export function switchRequiredInfo(
  error: unknown,
): SwitchRequiredInfo | null {
  if (!(error instanceof ApiError)) return null
  const code = error.code || (typeof error.details['code'] === 'string' ? error.details['code'] : '')
  if (code !== 'voucher_switch_required' && code !== 'voucher_in_use') {
    return null
  }
  return {
    code,
    message: error.message,
    maxDevices: numberFromDetails(error.details, 'max_devices') || 1,
    activeDevices: numberFromDetails(error.details, 'active_devices') || 1,
    cooldownSeconds: numberFromDetails(error.details, 'cooldown_seconds'),
  }
}

/** User-facing switch errors (never echo a full voucher code). */
export function switchErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return 'Could not switch this voucher. Check the code and try again.'
  }
  const code = error.code || (typeof error.details['code'] === 'string' ? error.details['code'] : '')
  switch (code) {
    case 'switch_secret_required':
    case 'invalid_switch_secret':
      return 'Enter the correct Switch Secret from your voucher SMS or receipt.'
    case 'switch_secret_locked': {
      const seconds =
        numberFromDetails(error.details, 'retry_after') ||
        numberFromDetails(error.details, 'cooldown_seconds') ||
        error.retryAfter ||
        0
      if (seconds > 0) {
        return `Too many incorrect Switch Secrets. Please try again in ${Math.ceil(seconds)} seconds.`
      }
      return 'Too many incorrect Switch Secrets. Please try again later.'
    }
    case 'device_not_verified':
      return 'This device could not be verified on the branch hotspot network. Connect to the hotspot Wi-Fi and try again.'
    case 'voucher_trial_not_switchable':
      return 'Free trial vouchers cannot be switched to another device.'
    case 'switch_cooldown': {
      const seconds =
        numberFromDetails(error.details, 'cooldown_seconds') ||
        numberFromDetails(error.details, 'retry_after') ||
        error.retryAfter ||
        0
      if (seconds > 0) {
        return `Please wait ${Math.ceil(seconds)} seconds before switching this voucher again.`
      }
      return 'Please wait before switching this voucher again.'
    }
    case 'router_unreachable':
      return 'The branch router could not be reached right now. Please try again.'
    case 'switch_conflict':
      return 'A switch for this voucher is already in progress. Please try again.'
    case 'voucher_expired':
      return 'This voucher has expired.'
    case 'voucher_voided':
      return 'This voucher has been voided.'
    case 'invalid_voucher_code':
    case 'voucher_not_found':
      return 'Check the full voucher code and try again.'
    default:
      return error.message || 'Could not switch this voucher. Please try again.'
  }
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
