/**
 * Runtime-configurable brand name for the admin/portal UI.
 *
 * Configured with `FRONTEND_BRAND_NAME` (or `VITE_BRAND_NAME`) at build/dev
 * time; falls back to Kubifa Hotspot.
 */
const configured = (
  import.meta.env.FRONTEND_BRAND_NAME ??
  import.meta.env.VITE_BRAND_NAME ??
  ''
).trim()

export const BRAND_NAME = configured || 'Kubifa Hotspot'
