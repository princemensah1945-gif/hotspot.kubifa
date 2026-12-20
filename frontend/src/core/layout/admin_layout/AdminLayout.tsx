/**
 * Admin shell used by back-office pages.
 *
 * Only Branches is wired today; the remaining navigation entries are visible
 * but inert so the shell matches the product design without pretending the
 * other modules exist.
 */

import { LogOut } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'

import { useAuth } from '@/auth/hook/useAuth'
import { Footer } from '@/core/component/Footer'
import { Header } from '@/core/component/Header'
import { styles } from '@/core/global_theme/styles'
import { SidebarNav } from '@/core/ui/sidebar'

export function AdminLayout() {
  const { signOut } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [isSidebarOpen, setIsSidebarOpen] = useState(() =>
    typeof window === 'undefined'
      ? true
      : window.matchMedia('(min-width: 1024px)').matches,
  )
  const [isLoggingOut, setIsLoggingOut] = useState(false)

  const toggleSidebar = useCallback(() => {
    setIsSidebarOpen((open) => !open)
  }, [])

  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 1024px)')
    const handleChange = (event: MediaQueryListEvent) => {
      setIsSidebarOpen(event.matches)
    }
    desktop.addEventListener('change', handleChange)
    return () => desktop.removeEventListener('change', handleChange)
  }, [])

  useEffect(() => {
    if (!window.matchMedia('(min-width: 1024px)').matches) {
      setIsSidebarOpen(false)
    }
  }, [location.pathname])

  const handleLogout = useCallback(async () => {
    setIsLoggingOut(true)
    try {
      await signOut()
    } catch {
      // The local session is cleared in `signOut`'s finally block either way.
    } finally {
      setIsLoggingOut(false)
      navigate('/login', { replace: true })
    }
  }, [navigate, signOut])

  return (
    <div className="min-h-screen bg-[var(--bg-main)]">
      <div className="sticky top-0 z-[9999]">
        <Header fullWidth onMenuClick={toggleSidebar} />
      </div>

      {isSidebarOpen ? (
        <button
          type="button"
          aria-label="Close navigation"
          onClick={toggleSidebar}
          className="fixed inset-x-0 bottom-0 top-16 z-[9998] bg-black/50 backdrop-blur-sm md:top-20 lg:hidden"
        />
      ) : null}

      <div className="flex min-h-[calc(100vh-4rem)] md:min-h-[calc(100vh-0rem)]">
        {isSidebarOpen ? (
          <aside
            aria-label="Primary"
            className="fixed bottom-0 left-0 top-16 z-[9999] flex w-72 flex-col bg-black text-white md:top-20 lg:sticky lg:bottom-auto lg:top-20 lg:z-30 lg:h-[calc(100vh-5rem)] lg:shrink-0"
          >
            <SidebarNav />

            <div className="border-t border-white/10 p-3">
              <button
                type="button"
                onClick={() => void handleLogout()}
                disabled={isLoggingOut}
                className="flex w-full items-center gap-3 rounded-lg bg-[var(--danger)] p-4 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--danger)_80%,black)] disabled:cursor-not-allowed disabled:opacity-60"
              >
                <LogOut className="h-4 w-4" aria-hidden="true" />
                {isLoggingOut ? 'Signing out…' : 'Logout'}
              </button>
            </div>
          </aside>
        ) : null}

        <div className="flex min-w-0 flex-1 flex-col">
          <main className={`w-full flex-1 ${styles.padding.main}`}>
            <Outlet />
          </main>

          <Footer fullWidth />
        </div>
      </div>
    </div>
  )
}
