import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'

import { styles } from '@/core/global_theme/styles'
import { NoPlansNotice } from '@/plans/component/NoPlansNotice'
import { readPendingPayment } from '@/plans/service/paymentReturn'
import { VoucherCard } from '@/plans/component/VoucherCard'

interface AccessBundle {
  id: string
  name: string
  priceMinor: number
  validityDays: number
}

/**
 * Dummy data - the admin will manage these later. Empty on purpose so the
 * "no plans" state is the one on screen today.
 */
const ACCESS_BUNDLES: AccessBundle[] = []

function formatPrice(priceMinor: number): string {
  return `GHS ${(priceMinor / 100).toFixed(2)}`
}

export function HomePage() {
  const navigate = useNavigate()

  useEffect(() => {
    const pending = readPendingPayment()
    if (!pending) return
    const portalPath = pending.branchSlug && pending.portalKey
      ? `/${pending.branchSlug}/${pending.portalKey}`
      : pending.branchId
        ? `/b/${pending.branchId}`
        : ''
    if (!portalPath) return
    navigate(
      `${portalPath}/pay/${pending.reference}/${pending.paymentToken}`,
      { replace: true },
    )
  }, [navigate])

  return (
    <section aria-labelledby="bundles-heading">
      <h1 id="bundles-heading" className={`m-0 ${styles.text.h2}`}>
        Available Access Bundles
      </h1>

      {/* Voucher takes the full first row; the bundles follow below it. */}
      <div className="mt-6 grid gap-5">
        <VoucherCard />

        {ACCESS_BUNDLES.length > 0 ? (
          <ul className="m-0 grid grid-cols-2 lg:grid-cols-3 list-none items-start gap-3 p-0 sm:gap-4">
            {ACCESS_BUNDLES.map((bundle) => (
              <li
                key={bundle.id}
                className="rounded-xl border border-[var(--text)] bg-[var(--bg-main)] p-5"
              >
                <h2 className={`m-0 ${styles.text.h5}`}>{bundle.name}</h2>
                <p className="m-0 mt-1 text-sm text-[var(--muted)]">
                  {bundle.validityDays} days - {formatPrice(bundle.priceMinor)}
                </p>
              </li>
            ))}
          </ul>
        ) : (
          <NoPlansNotice />
        )}
      </div>
    </section>
  )
}
