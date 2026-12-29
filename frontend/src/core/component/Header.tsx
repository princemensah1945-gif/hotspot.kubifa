import { LogIn, Menu } from 'lucide-react'
import { Link } from 'react-router-dom'

import { useAuth } from '@/auth/hook/useAuth'
import { BRAND_NAME } from '@/core/branding'
import { BrandName } from '@/core/component/BrandName'
import { styles } from '@/core/global_theme/styles'

interface HeaderProps {
  /** Admin shell: fill the available column instead of a centred max width. */
  fullWidth?: boolean
  /** Admin shell: render the sidebar toggle when signed in. */
  onMenuClick?: () => void
  /**
   * Owner portal only. In a branch portal (`/b/:branchId`) the visitors are
   * hotspot customers, so the admin Login link is not rendered at all.
   */
  showLogin?: boolean
  /** `dark` renders a transparent bar over the tower background. */
  variant?: 'light' | 'dark'
}

/**
 * Shared top bar. Signed-out visitors see the brand on the left and Login on
 * the right; signed-in admins see the brand on the left and the sidebar toggle
 * on the right, with Login hidden.
 */
export function Header({
  fullWidth = false,
  onMenuClick,
  showLogin = true,
  variant = 'light',
}: HeaderProps) {
  const { status } = useAuth()
  const isAuthenticated = status === 'authenticated'
  // Signed-in admins land on the overview; visitors keep the public portal.
  const brandTarget = isAuthenticated ? '/dashboard' : '/'
  const isDark = variant === 'dark'

  return (
    <header
      className={`${
        isDark
          ? `border-b border-white/15 ${styles.bg.glass}`
          : 'border-b border-[var(--text)] bg-[var(--bg-main)]'
      } ${styles.height.main}`}
    >
      <div
        className={`flex h-full w-full items-center justify-between gap-4 ${styles.padding.less} ${
          fullWidth ? '' : 'mx-auto max-w-7xl'
        }`}
      >
        <Link
          to={brandTarget}
          title={BRAND_NAME}
          className={`min-w-0 truncate no-underline ${styles.text.h1}`}
        >
          <BrandName variant={variant} />
        </Link>

        {isAuthenticated && onMenuClick ? (
          <button
            type="button"
            onClick={onMenuClick}
            aria-label="Toggle navigation"
            className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-[var(--text)] text-[var(--muted)] transition hover:border-[var(--accent)] hover:text-[var(--accent)]"
          >
            <Menu className="h-5 w-5" aria-hidden="true" />
          </button>
        ) : null}

        {status === 'anonymous' && showLogin ? (
          <Link
            to="/login"
            aria-label="Login"
            className={`${styles.button.primarySmall} inline-flex items-center justify-center gap-1.5 no-underline`}
          >
            {/* Icon-only on small screens, text from `sm` upwards. */}
            <LogIn aria-hidden="true" strokeWidth={2} className="h-4 w-4 sm:hidden" />
            <span className="hidden sm:inline">Login</span>
          </Link>
        ) : null}
      </div>
    </header>
  )
}
