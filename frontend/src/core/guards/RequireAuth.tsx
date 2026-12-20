/** Blocks the protected branch until an admin session is confirmed. */

import { Navigate, Outlet, useLocation } from 'react-router-dom'

import { useAuth } from '@/auth/hook/useAuth'
import { RouteFallback } from '@/core/guards/RouteFallback'

export function RequireAuth() {
  const { status } = useAuth()
  const location = useLocation()

  if (status === 'loading') return <RouteFallback />

  if (status === 'anonymous') {
    // Remember where the admin wanted to go so GuestOnly can send them back.
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    )
  }

  return <Outlet />
}
