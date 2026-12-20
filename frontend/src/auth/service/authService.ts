/**
 * Admin auth API (`/api/v1/auth/*`).
 *
 * Tokens are returned in the body by the backend, but this client deliberately
 * ignores them: the session lives in the HttpOnly `admin_at` / `admin_rt`
 * cookies that `apiFetch` sends on every request.
 */

import { apiFetch } from '@/core/api/client'
import type { AdminProfile, LoginPayload, TokenResponse } from '@/core/api/types'

let refreshInFlight: Promise<boolean> | null = null

export const authService = {
  login(credentials: LoginPayload): Promise<TokenResponse> {
    return apiFetch<TokenResponse>('/auth/login', {
      method: 'POST',
      body: credentials,
      authRetry: false,
    })
  },

  /**
   * Single-flight refresh: concurrent 401s share one rotation attempt, because
   * refresh tokens are single-use on the backend.
   */
  refresh(): Promise<boolean> {
    if (!refreshInFlight) {
      refreshInFlight = apiFetch<TokenResponse>('/auth/refresh', {
        method: 'POST',
        body: {},
        authRetry: false,
      })
        .then(() => true)
        .catch(() => false)
        .finally(() => {
          refreshInFlight = null
        })
    }
    return refreshInFlight
  },

  async logout(): Promise<void> {
    await apiFetch<void>('/auth/logout', {
      method: 'POST',
      body: {},
      authRetry: false,
    })
  },

  me(options?: { notifyUnauthorized?: boolean }): Promise<AdminProfile> {
    return apiFetch<AdminProfile>('/auth/me', {
      // The bootstrap probe 401s for signed-out visitors on public pages.
      notifyUnauthorized: options?.notifyUnauthorized ?? true,
    })
  },
}
