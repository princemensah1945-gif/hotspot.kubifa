/**
 * API location resolution.
 *
 * `FRONTEND_API_BASE_URL` is injected at build/dev time (see vite.config.ts
 * `envPrefix`). When it is empty the app talks to the same origin and relies on
 * the Vite dev proxy (`/api` -> backend) or the PaaS reverse proxy in
 * production.
 */

const RAW_BASE_URL = import.meta.env.FRONTEND_API_BASE_URL ?? import.meta.env.VITE_API_BASE_URL ?? ''

/** Base URL without a trailing slash, so path joining stays predictable. */
export const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, '')

/** Every backend router is mounted under this prefix. */
export const API_V1_PREFIX = '/api/v1'

/** Build the absolute URL for a route such as `/auth/login`. */
export function apiUrl(path: string): string {
  const suffix = path.startsWith('/') ? path : `/${path}`
  return `${API_BASE_URL}${API_V1_PREFIX}${suffix}`
}
