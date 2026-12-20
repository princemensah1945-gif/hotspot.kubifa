import { Outlet, useParams } from 'react-router-dom'

import { Footer } from '@/core/component/Footer'
import { Header } from '@/core/component/Header'
import { WhatsAppFab } from '@/core/component/WhatsAppFab'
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

  return (
    <div className="min-h-screen bg-[var(--bg-soft)]">
      <div className="mx-auto flex min-h-screen w-full max-w-7xl flex-col overflow-hidden border border-[var(--text)] bg-[var(--bg-main)]">
        <Header showLogin={!branchId} />

        <main className={`flex-1 ${styles.padding.main}`}>
          <Outlet />
        </main>

        <Footer />
      </div>

      {/* Floating support chat: bottom-right, portal pages only. */}
      <WhatsAppFab />
    </div>
  )
}
