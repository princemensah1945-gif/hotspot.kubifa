/** Centred card shell shared by every unauthenticated screen. */

import type { ReactNode } from 'react'

import { TOWER_BACKGROUND_URL } from '@/core/background'
import { styles } from '@/core/global_theme/styles'

interface AuthLayoutProps {
  title: ReactNode
  subtitle?: string
  children: ReactNode
}

export function AuthLayout({ title, subtitle, children }: AuthLayoutProps) {
  return (
    <main
      className="relative grid min-h-screen place-items-center bg-black bg-cover bg-center bg-no-repeat px-4 py-10"
      style={{ backgroundImage: `url("${TOWER_BACKGROUND_URL}")` }}
    >
      {/* Black overlay keeps the card readable over the tower photo. */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-black/60"
      />

      <section
        className={`relative z-10 w-full max-w-md rounded-2xl p-6 shadow-2xl md:p-8 ${styles.bg.darkBlur}`}
      >
        <header>
          <h1 className={`m-0 !text-white ${styles.form.title}`}>{title}</h1>
          {subtitle ? (
            <p className={`mb-6 mt-1 !text-white/70 ${styles.form.importMessage}`}>
              {subtitle}
            </p>
          ) : null}
        </header>

        {children}

      </section>
    </main>
  )
}
