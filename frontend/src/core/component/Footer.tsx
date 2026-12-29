import { BRAND_NAME } from '@/core/branding'
import { styles } from '@/core/global_theme/styles'

interface FooterProps {
  /** Admin shell: fill the available column instead of a centred max width. */
  fullWidth?: boolean
  /** `dark` renders light text over the tower background. */
  variant?: 'light' | 'dark'
}

/** Public footer: copyright + credit. Design only, no links wired yet. */
export function Footer({ fullWidth = false, variant = 'light' }: FooterProps) {
  const isDark = variant === 'dark'

  return (
    <footer
      className={`mt-auto w-full ${
        isDark
          ? `border-t border-white/15 ${styles.bg.glassBlur}`
          : 'border-t border-[var(--text)]'
      }`}
    >
      <div
        className={`flex w-full flex-col items-center justify-between gap-1 px-4 py-5 text-center text-xs ${
          isDark ? 'text-white/70' : 'text-[var(--muted)]'
        } md:flex-row md:px-6 md:py-6 md:text-left xl:px-8 ${
          fullWidth ? '' : 'mx-auto max-w-7xl'
        }`}
      >
        <p className="m-0">© 2026 {BRAND_NAME}. All Rights Reserved.</p>
        <p className="m-0">
          <a
            href="https://softenprise.com/"
            target="_blank"
            rel="noreferrer noopener"
            className="inline-flex items-center gap-1.5 transition hover:text-[var(--accent)]"
          >
            <span>Product of</span>
            <img
              src="/softenprise-logo.png"
              alt="Softenprise"
              className="h-4 w-4 shrink-0"
            />
          </a>
        </p>
      </div>
    </footer>
  )
}
