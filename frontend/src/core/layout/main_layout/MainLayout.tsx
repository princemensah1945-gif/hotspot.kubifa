import { Outlet, useParams } from 'react-router-dom'

import { Footer } from '@/core/component/Footer'
import { Header } from '@/core/component/Header'
import { styles } from '@/core/global_theme/styles'

/**
 * Visitor-facing shell: one white panel on a light page, with the shared
 * header and footer. Auth pages keep their own centred AuthLayout.
 *
 * `useParams` resolves the CHILD route's params, so on `/b/:branchId` the
 * header knows a branch is in context and drops the admin Login button. On `/`
 * (the owner portal) there is no branch, so Login is shown.
 */
export function MainLayout() {
  const { branchId } = useParams<{ branchId?: string }>()
  const isBranchPortal = Boolean(branchId)

  if (isBranchPortal) {
    return (
      <div
        className="relative min-h-screen w-full overflow-hidden bg-black text-white"
        style={{
          backgroundImage: "url('/tower_b.jpg')",
          backgroundSize: 'cover',
          backgroundPosition: 'center',
        }}
      >
        {/* Blur the whole background so the tower photo stays soft behind
            the portal content. */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 backdrop-blur-3xl"
        />

        {/* Dark overlay keeps the portal cards readable over the tower photo. */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-black/[0.65]"
        />

        <div className="relative z-10 mx-auto flex min-h-screen w-full max-w-7xl flex-col">
          <Header showLogin={false} variant="dark" />

          {/* Thin side lines join the header's bottom rule to the footer's top
              rule, framing the portal column. */}
          <main
            className={`flex-1 border-x border-white/15 ${styles.padding.main}`}
          >
            <Outlet />
          </main>

          <Footer variant="dark" />
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-[var(--bg-soft)]">
      <div className="mx-auto flex min-h-screen w-full max-w-7xl flex-col overflow-hidden border border-[var(--text)] bg-[var(--bg-main)]">
        <Header showLogin={!branchId} />

        <main className={`flex-1 ${styles.padding.main}`}>
          <Outlet />
        </main>

        <Footer />
      </div>
    </div>
  )
}
