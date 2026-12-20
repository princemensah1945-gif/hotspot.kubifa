/** Centred card shell shared by every unauthenticated screen. */

import type { ReactNode } from 'react'

import { styles } from '@/core/global_theme/styles'

interface AuthLayoutProps {
  title: string
  subtitle?: string
  children: ReactNode
}

export function AuthLayout({ title, subtitle, children }: AuthLayoutProps) {
  return (
    <main className="grid min-h-screen place-items-center">
      <section className={`surface-card w-full max-w-md border rounded-2xl ${styles.padding.main}`}>
        <header>
          <h1 className={`m-0 text-[var(--main-dark)] ${styles.form.title}`}>
            {title}
          </h1>
          {subtitle ? <p className={`mb-6 mt-1 ${styles.form.importMessage}`}>{subtitle}</p> : null}
        </header>

        {children}

      </section>
    </main>
  )
}
