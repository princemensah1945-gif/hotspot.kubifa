/**
 * Persists the short-lived paid-checkout return context in the browser.
 *
 * ExpressPay may redirect back to the portal root instead of the branch URL
 * configured per checkout, so the branch/MAC/reference are also kept in
 * sessionStorage and recovered by HomePage as a fallback.
 */

const STORAGE_KEY = 'hotspot.kubifa:payment-return'
const MAX_AGE_MS = 30 * 60 * 1000

export interface PendingPaymentReturn {
  branchId: number
  mac: string
  reference: string
  paymentToken: string
  createdAt: number
}

export function savePendingPayment(
  value: Omit<PendingPaymentReturn, 'createdAt'>,
): void {
  if (typeof window === 'undefined') return
  try {
    const payload: PendingPaymentReturn = {
      ...value,
      createdAt: Date.now(),
    }
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(payload))
  } catch {
    // Storage can be blocked in private modes; the return URL still works.
  }
}

export function readPendingPayment(
  branchId?: number | null,
): PendingPaymentReturn | null {
  if (typeof window === 'undefined') return null
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<PendingPaymentReturn>
    if (
      typeof parsed.branchId !== 'number' ||
      typeof parsed.mac !== 'string' ||
      typeof parsed.reference !== 'string' ||
      typeof parsed.paymentToken !== 'string' ||
      typeof parsed.createdAt !== 'number'
    ) {
      return null
    }
    if (Date.now() - parsed.createdAt > MAX_AGE_MS) {
      window.sessionStorage.removeItem(STORAGE_KEY)
      return null
    }
    if (branchId !== undefined && branchId !== null && parsed.branchId !== branchId) {
      return null
    }
    return parsed as PendingPaymentReturn
  } catch {
    return null
  }
}

export function clearPendingPayment(): void {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.removeItem(STORAGE_KEY)
  } catch {
    // Ignore storage failures.
  }
}
