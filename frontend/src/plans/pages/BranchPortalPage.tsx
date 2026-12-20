import { useState } from 'react'
import { Navigate, useParams, useSearchParams } from 'react-router-dom'

import { styles } from '@/core/global_theme/styles'
import { NoPlansNotice } from '@/plans/component/NoPlansNotice'
import { PlanCard } from '@/plans/component/PlanCard'
import { PlanPurchaseModal } from '@/plans/component/PlanPurchaseModal'
import { VoucherCard } from '@/plans/component/VoucherCard'
import { usePublicPlans } from '@/plans/hook/usePublicPlans'
import {
  publicPlanService,
  purchaseErrorMessage,
  type PublicPlan,
} from '@/plans/service/publicPlanService'

/**
 * Branch portal (`/b/:branchId`) - the page a hotspot client is redirected to.
 *
 * It shows ONLY the plans assigned to that branch. Because the URL carries a
 * branch, this is the customer view: the header hides the admin Login button
 * (see `MainLayout`). The bare `/` route is the owner view and keeps Login.
 */
export function BranchPortalPage() {
  const { branchId: rawBranchId } = useParams<{ branchId: string }>()
  const [searchParams] = useSearchParams()

  // The router's interception page forwards the client MAC; checkout needs it
  // so the voucher is provisioned for the device that is actually connecting.
  const macAddress = searchParams.get('mac') ?? ''

  const [buyingPlanId, setBuyingPlanId] = useState<number | null>(null)
  const [selectedPlan, setSelectedPlan] = useState<PublicPlan | null>(null)
  const [buyError, setBuyError] = useState<string | null>(null)

  const parsed = Number(rawBranchId)
  const isValidBranch = Number.isInteger(parsed) && parsed > 0

  // `null` = no branch in the URL; the hook then stays idle.
  const { plans, isLoading, error } = usePublicPlans(
    isValidBranch ? parsed : null,
  )

  /** Buy asks for the MoMo number first; checkout starts from the dialog. */
  function openCheckout(plan: PublicPlan) {
    if (!macAddress || buyingPlanId !== null) return
    setBuyError(null)
    setSelectedPlan(plan)
  }

  function closeCheckout() {
    if (buyingPlanId !== null) return
    setSelectedPlan(null)
    setBuyError(null)
  }

  async function handlePay(phone: string) {
    if (!selectedPlan || buyingPlanId !== null) return

    setBuyError(null)
    setBuyingPlanId(selectedPlan.id)

    try {
      const { checkout_url: checkoutUrl } = await publicPlanService.purchase({
        plan_id: selectedPlan.id,
        mac_address: macAddress,
        // Named by the customer and stored on the ledger row: the webhook
        // uses it to SMS the voucher code after payment.
        phone,
      })
      // Hand the customer to ExpressPay; the webhook provisions the voucher.
      window.location.assign(checkoutUrl)
    } catch (cause) {
      setBuyError(purchaseErrorMessage(cause))
      setBuyingPlanId(null)
    }
  }

  // A malformed branch id (/b/abc, /b/0) is not a catalogue: send the visitor
  // to the root portal instead of rendering an empty branch page.
  if (!isValidBranch) return <Navigate to="/" replace />

  return (
    <section aria-labelledby="bundles-heading">
      <h1 id="bundles-heading" className={`m-0 ${styles.text.h2}`}>
        Available Access Bundles
      </h1>

      {/* Voucher takes the full first row; the bundles follow below it. */}
      <div className="mt-6 grid gap-5">
        <VoucherCard />

        {error ? (
          <p role="alert" className={styles.form.notice}>
            {error}
          </p>
        ) : isLoading ? (
          <div
            aria-live="polite"
            className="grid place-items-center rounded-full bg-[var(--bg-soft)] p-6"
          >
            <p className="m-0 text-center text-xs font-semibold uppercase leading-relaxed tracking-[0.14em] text-[var(--muted)]">
              Loading plans...
            </p>
          </div>
        ) : plans.length > 0 ? (
          <ul className="m-0 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3  list-none items-start gap-3 p-0 sm:gap-4">
            {plans.map((plan) => (
              <PlanCard
                key={plan.id}
                plan={plan}
                onBuy={openCheckout}
                isBuying={buyingPlanId === plan.id}
                canBuy={macAddress !== ''}
              />
            ))}
          </ul>
        ) : (
          <NoPlansNotice />
        )}
      </div>

      <PlanPurchaseModal
        key={selectedPlan?.id ?? 'closed'}
        plan={selectedPlan}
        isBusy={buyingPlanId !== null}
        error={buyError}
        onClose={closeCheckout}
        onPay={handlePay}
      />
    </section>
  )
}
