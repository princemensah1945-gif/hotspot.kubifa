/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Absolute or relative base URL for the API (e.g. http://localhost:8000). */
  readonly FRONTEND_API_BASE_URL?: string
  /** Alias kept for teams that prefer the standard Vite prefix. */
  readonly VITE_API_BASE_URL?: string
  /** Support number behind the portal's floating WhatsApp button. */
  readonly FRONTEND_WHATSAPP_NUMBER?: string
  /** Alias kept for teams that prefer the standard Vite prefix. */
  readonly VITE_WHATSAPP_NUMBER?: string
  /** Country calling code applied to locally-formatted numbers (`233`). */
  readonly FRONTEND_WHATSAPP_COUNTRY_CODE?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
