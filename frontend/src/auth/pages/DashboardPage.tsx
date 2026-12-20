import { useCallback, useState } from 'react'

import { useAuth } from '@/auth/hook/useAuth'
import { styles } from '@/core/global_theme/styles'

interface ProfileRowProps {
  label: string
  value: string | number
  mono?: boolean
}

function ProfileRow({ label, value, mono = false }: ProfileRowProps) {
  return (
    <div className="flex justify-between gap-4 border-b border-[var(--text)] pb-2 last:border-0 last:pb-0">
      <dt className="text-sm text-[var(--muted)]">{label}</dt>
      <dd className={`m-0 font-semibold ${mono ? 'font-mono text-sm' : ''}`}>{value}</dd>
    </div>
  )
}

export function DashboardPage() {
  const { admin, signOut } = useAuth()
  const [isSigningOut, setIsSigningOut] = useState(false)

  const handleSignOut = useCallback(() => {
    setIsSigningOut(true)
    void signOut().finally(() => setIsSigningOut(false))
  }, [signOut])

  return (
    <div className="mx-auto w-full max-w-2xl">
      <section className="w-full rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] p-6 shadow-sm md:p-8">
        <header className="mb-6 flex items-start justify-between gap-4">
          <div>
            <h1 className={`m-0 text-[var(--main-dark)] ${styles.text.h2}`}>JCN</h1>
            <p className="m-0 mt-1 text-sm text-[var(--muted)]">Admin console</p>
          </div>
          <button
            type="button"
            className={styles.button.secondary}
            onClick={handleSignOut}
            disabled={isSigningOut}
          >
            {isSigningOut ? 'Signing out…' : 'Sign out'}
          </button>
        </header>

        <div className="rounded-xl border border-[var(--text)] bg-[var(--bg-soft)] p-5">
          <h2 className="mb-3 mt-0 text-sm uppercase tracking-[0.12em] text-[var(--muted)]">
            Signed-in account
          </h2>
          {admin ? (
            <dl className="m-0 grid gap-3">
              <ProfileRow label="Email" value={admin.email} />
              <ProfileRow label="Phone" value={admin.phone ?? '—'} />
              <ProfileRow label="Status" value={admin.is_active ? 'Active' : 'Disabled'} />
              <ProfileRow label="Admin ID" value={admin.id} mono />
            </dl>
          ) : (
            <p className="m-0 text-sm text-[var(--muted)]">No profile loaded.</p>
          )}
        </div>

        <p className="m-0 mt-6 text-xs text-[var(--muted)]">
          Session cookies are HttpOnly - the browser never stores tokens in JavaScript.
        </p>
      </section>
    </div>
  )
}
