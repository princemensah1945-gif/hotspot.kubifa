/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Absolute or relative base URL for the API (e.g. http://localhost:8000). */
  readonly FRONTEND_API_BASE_URL?: string
  /** Alias kept for teams that prefer the standard Vite prefix. */
  readonly VITE_API_BASE_URL?: string
  /** Brand name shown in the admin/portal header, login and footer. */
  readonly FRONTEND_BRAND_NAME?: string
  /** Alias kept for teams that prefer the standard Vite prefix. */
  readonly VITE_BRAND_NAME?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
