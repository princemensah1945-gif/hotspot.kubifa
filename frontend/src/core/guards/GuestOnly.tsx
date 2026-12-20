/** Keeps signed-in admins away from the login page. */

import { Navigate, Outlet, useLocation } from 'react-router-dom'

import { useAuth } from '@/auth/hook/useAuth'
import { RouteFallback } from '@/core/guards/RouteFallback'

interface RedirectState {
  from?: unknown
}

/** Where a signed-in admin lands when no deep link was requested. */
const DEFAULT_AUTHENTICATED_PATH = '/dashboard'

function resolveRedirect(state: unknown): string {
  if (state && typeof state === 'object') {
    const from = (state as RedirectState).from
    // Only same-app absolute paths are safe redirect targets.
    if (typeof from === 'string' && from.startsWith('/') && !from.startsWith('/login')) {
      return from
    }
  }
  return DEFAULT_AUTHENTICATED_PATH
}

export function GuestOnly() {
  const { status } = useAuth()
  const location = useLocation()

  if (status === 'loading') return <RouteFallback />
  if (status === 'authenticated') return <Navigate to={resolveRedirect(location.state)} replace />

  return <Outlet />
}
