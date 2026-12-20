/**
 * The single fetch wrapper used by every service module.
 *
 * Responsibilities:
 *   * send the HttpOnly session cookies (`credentials: 'include'`),
 *   * normalise backend `{ error: { code, message } }` envelopes into `ApiError`,
 *   * retry a 401 exactly once after rotating the refresh token.
 *
 * It never stores tokens: the backend owns the `admin_at` / `admin_rt` cookie
 * pair, so JavaScript cannot read or leak them.
 */

import { apiUrl } from './config'

/** Thrown for every non-2xx response and for transport failures. */
export class ApiError extends Error {
  /** HTTP status, or 0 when the request never reached the API. */
  readonly status: number
  /** Stable machine-readable code (`invalid_credentials`, `rate_limited`, ...). */
  readonly code: string
  /** Seconds to wait, parsed from the `Retry-After` header (login lockout). */
  readonly retryAfter: number | null
  /** Extra fields from the error envelope (or FastAPI validation payload). */
  readonly details: Record<string, unknown>

  constructor(
    message: string,
    options: {
      status: number
      code: string
      retryAfter?: number | null
      details?: Record<string, unknown>
    },
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = options.status
    this.code = options.code
    this.retryAfter = options.retryAfter ?? null
    this.details = options.details ?? {}
  }
}

export interface ApiRequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  headers?: Record<string, string>
  signal?: AbortSignal
  /** Set to false when a 401 must surface instead of triggering a refresh. */
  authRetry?: boolean
  /**
   * Set to false for requests that legitimately 401 when signed out (the
   * bootstrap `/auth/me` probe), so they do not force a redirect to /login.
   */
  notifyUnauthorized?: boolean
}

type RefreshHandler = () => Promise<boolean>
type UnauthorizedHandler = () => void

let refreshHandler: RefreshHandler | null = null
let unauthorizedHandler: UnauthorizedHandler | null = null

/**
 * Registered once by the auth provider. Returns true when a fresh access
 * token was obtained and the original request is worth retrying.
 */
export function setRefreshHandler(handler: RefreshHandler | null): void {
  refreshHandler = handler
}

/**
 * Registered once by the auth provider. Called when a 401 survives a refresh
 * attempt (idle timeout, revoked token, expired session) so the app can drop
 * its local state and redirect to /login.
 */
export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler
}

async function send(path: string, options: ApiRequestOptions): Promise<Response> {
  const { method = 'GET', body, headers, signal } = options
  const hasBody = body !== undefined

  try {
    return await fetch(apiUrl(path), {
      method,
      credentials: 'include',
      cache: 'no-store',
      headers: {
        Accept: 'application/json',
        ...(hasBody ? { 'Content-Type': 'application/json' } : {}),
        ...headers,
      },
      body: hasBody ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch (error) {
    // Caller-initiated aborts must not be reported as API failures.
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('Cannot reach the API. Check that the backend is running.', {
      status: 0,
      code: 'network_error',
    })
  }
}

async function readPayload(response: Response): Promise<unknown> {
  if (response.status === 204) return null
  const text = await response.text()
  if (text.length === 0) return null
  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}

function errorDetails(payload: unknown): Record<string, unknown> {
  if (payload && typeof payload === 'object') {
    const record = payload as Record<string, unknown>
    const envelope = record['error']
    if (envelope && typeof envelope === 'object') {
      return envelope as Record<string, unknown>
    }
    return record
  }
  return {}
}

function retryAfterSeconds(response: Response): number | null {
  const raw = response.headers.get('Retry-After')
  if (!raw) return null

  const seconds = Number(raw)
  if (Number.isFinite(seconds)) return Math.max(0, Math.ceil(seconds))

  const timestamp = Date.parse(raw)
  if (Number.isNaN(timestamp)) return null
  return Math.max(0, Math.ceil((timestamp - Date.now()) / 1000))
}

export async function apiFetch<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T> {
  const { authRetry = true, notifyUnauthorized = true } = options
  const response = await send(path, options)

  // Access token expired: rotate the refresh token once, then replay.
  if (response.status === 401 && authRetry) {
    const refreshed = refreshHandler
      ? await refreshHandler().catch(() => false)
      : false

    if (refreshed) {
      return apiFetch<T>(path, { ...options, authRetry: false })
    }

    // Refresh failed (Redis idle key expired / token revoked): the session is
    // truly dead, so clear local state and let the router send the user back.
    if (notifyUnauthorized) unauthorizedHandler?.()
  }

  const payload = await readPayload(response)

  if (!response.ok) {
    const details = errorDetails(payload)
    const message =
      typeof details['message'] === 'string' && details['message'].length > 0
        ? details['message']
        : `Request failed with HTTP ${response.status}.`

    throw new ApiError(message, {
      status: response.status,
      code: typeof details['code'] === 'string' ? details['code'] : 'http_error',
      retryAfter: retryAfterSeconds(response),
      details,
    })
  }

  return payload as T
}
