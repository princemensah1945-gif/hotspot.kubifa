/**
 * Floating "( Get Voucher )" WhatsApp button for the public portal.
 *
 * The number lives in the environment (`FRONTEND_WHATSAPP_NUMBER`, injected by
 * docker-compose and exposed through Vite's `envPrefix`), so support can change
 * it without a rebuild of the app code.
 *
 * `wa.me` only accepts E.164 digits (country code, no `+`, no trunk zero), so a
 * local number is normalised with `FRONTEND_WHATSAPP_COUNTRY_CODE`:
 *
 *   `0544329567`        -> `233544329567`   (0 dropped, country code added)
 *   `+233 54 432 9567`  -> `233544329567`
 *   `233544329567`      -> unchanged
 *
 * With no number configured - or outside a branch portal (`/b/:branchId`) -
 * the button renders nothing, so a deployment that has not set the variable and
 * the owner/root portal never show a dead link.
 */

import { useParams } from 'react-router-dom'

const RAW_NUMBER =
  import.meta.env.FRONTEND_WHATSAPP_NUMBER ??
  import.meta.env.VITE_WHATSAPP_NUMBER ??
  ''

/** Ghana by default; override per deployment (e.g. 234, 225). */
const COUNTRY_CODE = (
  import.meta.env.FRONTEND_WHATSAPP_COUNTRY_CODE ?? '233'
)
  .replace(/[^\d]/g, '')
  .replace(/^0+/, '')

/**
 * `0544329567` -> `233544329567`. A bare `0544329567` link is what makes
 * wa.me answer "this page could not be loaded".
 */
export function toInternationalNumber(raw: string, countryCode = COUNTRY_CODE): string {
  const digits = (raw || '').replace(/[^\d]/g, '').replace(/^00/, '')
  if (!digits) return ''

  // Already international.
  if (countryCode && digits.startsWith(countryCode)) return digits

  // Local trunk prefix: 0544329567 -> 233 + 544329567.
  if (digits.startsWith('0')) {
    return `${countryCode}${digits.replace(/^0+/, '')}`
  }

  // National number typed without the zero (544329567).
  if (countryCode && digits.length <= 10) {
    return `${countryCode}${digits}`
  }

  return digits
}

export const WHATSAPP_NUMBER = toInternationalNumber(RAW_NUMBER)

const PREFILL_MESSAGE = 'Hello, I would like to get a voucher for the Wi-Fi.'

/** WhatsApp glyph (the brand mark lucide does not ship). */
function WhatsAppIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      aria-hidden="true"
      fill="currentColor"
      className="h-5 w-5 shrink-0"
    >
      <path d="M17.47 14.38c-.3-.15-1.76-.87-2.03-.97-.27-.1-.47-.15-.67.15-.2.3-.77.97-.94 1.17-.17.2-.35.22-.65.07-.3-.15-1.26-.46-2.4-1.48-.89-.79-1.49-1.77-1.66-2.07-.17-.3-.02-.46.13-.61.13-.13.3-.35.45-.52.15-.17.2-.3.3-.5.1-.2.05-.37-.02-.52-.08-.15-.67-1.61-.92-2.2-.24-.58-.49-.5-.67-.51h-.57c-.2 0-.52.07-.79.37-.27.3-1.04 1.02-1.04 2.48 0 1.46 1.06 2.87 1.21 3.07.15.2 2.09 3.2 5.07 4.48.71.31 1.26.49 1.69.63.71.23 1.36.2 1.87.12.57-.09 1.76-.72 2.01-1.41.25-.7.25-1.29.17-1.41-.07-.12-.27-.2-.57-.35z" />
      <path d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.46 1.32 4.96L2 22l5.25-1.38a9.87 9.87 0 0 0 4.79 1.22h.01c5.46 0 9.91-4.45 9.91-9.91C21.96 6.45 17.5 2 12.04 2zm0 18.13h-.01a8.2 8.2 0 0 1-4.18-1.15l-.3-.18-3.11.82.83-3.04-.2-.31a8.18 8.18 0 0 1-1.26-4.36c0-4.54 3.7-8.23 8.24-8.23a8.23 8.23 0 0 1 0 16.45z" />
    </svg>
  )
}

export function WhatsAppFab() {
  // Only the branch portal (`/b/:branchId`) belongs to a hotspot customers can
  // buy at; the owner/root portal has no branch, so the button is hidden.
  const { branchId } = useParams<{ branchId?: string }>()

  if (!WHATSAPP_NUMBER || !branchId) return null

  const href = `https://wa.me/${WHATSAPP_NUMBER}?text=${encodeURIComponent(
    PREFILL_MESSAGE,
  )}`

  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      aria-label="Get your voucher on WhatsApp"
      className="fixed bottom-[max(1.25rem,env(safe-area-inset-bottom))] right-4 z-40 inline-flex items-center gap-2 rounded-full bg-[#25D366] px-4 py-3 text-sm font-bold text-white shadow-[0_10px_30px_-10px_rgba(2,44,34,0.65)] transition hover:bg-[#1EBE5B] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#25D366] active:scale-[0.98]"
    >
      <WhatsAppIcon />
      <span className="whitespace-nowrap">Get Voucher</span>
    </a>
  )
}
