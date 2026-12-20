/**
 * Session state for the whole app.
 *
 * `status` starts as `loading` until `/auth/me` answers, which is what makes
 * the route guards flicker-free: they render a fallback instead of bouncing
 * a signed-in admin to the login page on every reload.
 *
 * Idle policy (mirrors the backend Redis TTL):
 *   * every user gesture refreshes `lastActivity`;
 *   * once a minute we check whether the admin has been idle for 15 minutes
 *     (-> hard logout) or whether the access token is ~14 minutes old and the
 *     admin is still around (-> silent refresh).
 *
 * The frontend timer is only a UX optimisation; the Redis key TTL is what
 * actually prevents a crafted client from keeping a dead session alive.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { useNavigate } from 'react-router-dom'

import { authService } from '@/auth/service/authService'
import { setRefreshHandler, setUnauthorizedHandler } from '@/core/api/client'
import type { AdminProfile } from '@/core/api/types'

export type AuthStatus = 'loading' | 'authenticated' | 'anonymous'

export interface AuthContextValue {
  status: AuthStatus
  admin: AdminProfile | null
  signIn: (identifier: string, password: string) => Promise<void>
  signOut: () => Promise<void>
}

/** Hard ceiling: 15 minutes without activity ends the session. */
const IDLE_TIMEOUT_MS = 15 * 60 * 1000
/** Refresh the access token once it is ~14 minutes old (before exp). */
const TOKEN_REFRESH_AGE_MS = 14 * 60 * 1000
/** Timer cadence required by the spec: one check per minute. */
const ACTIVITY_CHECK_INTERVAL_MS = 60 * 1000
/** Throttle activity writes: mousemove fires hundreds of times per second. */
const ACTIVITY_THROTTLE_MS = 1000

const ACTIVITY_EVENTS = [
  'mousemove',
  'keydown',
  'mousedown',
  'scroll',
  'touchstart',
] as const

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate()
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [admin, setAdmin] = useState<AdminProfile | null>(null)

  const lastActivityRef = useRef(Date.now())
  const lastRefreshRef = useRef(Date.now())
  const endingSessionRef = useRef(false)

  const markActive = useCallback(() => {
    lastActivityRef.current = Date.now()
  }, [])

  /**
   * Single teardown path for user logout, idle timeout and dead 401s.
   * `revoke: false` is used when the backend already rejected the token.
   */
  const endSession = useCallback(
    async ({ revoke }: { revoke: boolean }) => {
      if (endingSessionRef.current) return
      endingSessionRef.current = true
      try {
        if (revoke) {
          // Best effort: the refresh key may already be gone.
          await authService.logout().catch(() => undefined)
        }
      } finally {
        setAdmin(null)
        setStatus('anonymous')
        endingSessionRef.current = false
        navigate('/login', { replace: true })
      }
    },
    [navigate],
  )

  // Give the API client a way to rotate the session on a 401, and a way to
  // tell us when rotation is impossible (idle timeout / revoked token).
  useEffect(() => {
    setRefreshHandler(async () => {
      const refreshed = await authService.refresh()
      // Keep the silent-refresh timer in sync with 401-driven rotations.
      if (refreshed) lastRefreshRef.current = Date.now()
      return refreshed
    })
    setUnauthorizedHandler(() => {
      void endSession({ revoke: false })
    })
    return () => {
      setRefreshHandler(null)
      setUnauthorizedHandler(null)
    }
  }, [endSession])

  // Bootstrap from the HttpOnly cookie on first load / hard reload.
  useEffect(() => {
    let cancelled = false

    authService
      .me({ notifyUnauthorized: false })
      .then((profile) => {
        if (cancelled) return
        setAdmin(profile)
        setStatus('authenticated')
        markActive()
        lastRefreshRef.current = Date.now()
      })
      .catch(() => {
        if (cancelled) return
        setAdmin(null)
        setStatus('anonymous')
      })

    return () => {
      cancelled = true
    }
  }, [markActive])

  // Inactivity tracker + silent refresh timer (authenticated only).
  useEffect(() => {
    if (status !== 'authenticated') return

    let lastRecordedAt = 0
    const handleActivity = () => {
      const now = Date.now()
      // Ignore bursts; anything under a second is not a new user action.
      if (now - lastRecordedAt < ACTIVITY_THROTTLE_MS) return
      lastRecordedAt = now

      // The tab may have been suspended (or the server killed the session
      // while we were away): do not resurrect an expired window.
      if (now - lastActivityRef.current >= IDLE_TIMEOUT_MS) {
        void endSession({ revoke: true })
        return
      }
      lastActivityRef.current = now
    }

    for (const eventName of ACTIVITY_EVENTS) {
      window.addEventListener(eventName, handleActivity, { passive: true })
    }

    const timerId = window.setInterval(() => {
      const now = Date.now()
      const idleFor = now - lastActivityRef.current

      // 15 minutes of silence: kill the session locally and on the server.
      if (idleFor >= IDLE_TIMEOUT_MS) {
        void endSession({ revoke: true })
        return
      }

      // Still active, but the access token is nearing expiry: slide forward.
      if (now - lastRefreshRef.current >= TOKEN_REFRESH_AGE_MS) {
        void authService.refresh().then((refreshed) => {
          if (refreshed) {
            lastRefreshRef.current = Date.now()
          } else {
            // Redis idle key is gone or the token was revoked.
            void endSession({ revoke: false })
          }
        })
      }
    }, ACTIVITY_CHECK_INTERVAL_MS)

    return () => {
      for (const eventName of ACTIVITY_EVENTS) {
        window.removeEventListener(eventName, handleActivity)
      }
      window.clearInterval(timerId)
    }
  }, [status, endSession])

  const signIn = useCallback(
    async (identifier: string, password: string) => {
      await authService.login({ identifier, password })
      const profile = await authService.me()
      setAdmin(profile)
      setStatus('authenticated')
      markActive()
      lastRefreshRef.current = Date.now()
    },
    [markActive],
  )

  const signOut = useCallback(async () => {
    await endSession({ revoke: true })
  }, [endSession])

  const value = useMemo<AuthContextValue>(
    () => ({ status, admin, signIn, signOut }),
    [status, admin, signIn, signOut],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used inside <AuthProvider>.')
  }
  return context
}
