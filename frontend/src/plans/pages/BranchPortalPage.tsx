import { useEffect, useState } from 'react'
import {
  Navigate,
  useNavigate,
  useParams,
  useSearchParams,
} from 'react-router-dom'

import { ApiError } from '@/core/api/client'
import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import { NoPlansNotice } from '@/plans/component/NoPlansNotice'
import { PlanCard } from '@/plans/component/PlanCard'
import { PlanPurchaseModal } from '@/plans/component/PlanPurchaseModal'
import { VoucherCard } from '@/plans/component/VoucherCard'
import { VoucherSwitchCard } from '@/plans/component/VoucherSwitchCard'
import { usePortalContext } from '@/plans/hook/usePortalContext'
import { usePublicPlans } from '@/plans/hook/usePublicPlans'
import {
  clearPendingPayment,
  readPendingPayment,
  savePendingPayment,
} from '@/plans/service/paymentReturn'
import {
  readLastPortalMac,
  rememberPortalBranch,
  rememberPortalMac,
} from '@/plans/service/portalBranch'
import {
  publicPlanService,
  purchaseErrorMessage,
  type PublicPlan,
} from '@/plans/service/publicPlanService'
import { publicSessionService } from '@/sessions/service/publicSessionService'
import {
  buildStatusDestination,
  parseAllowedRouterLoginUrl,
  submitToRouter,
} from '@/vouchers/service/routerLogin'
import {
  publicVoucherService,
  switchErrorMessage,
  type SwitchRequiredInfo,
} from '@/vouchers/service/publicVoucherService'

/**
 * Older return URLs carried the signed token in the query string, which
 * ExpressPay then suffixed with `?order-id=...&token=...`. Cut anything after
 * the injected `?` so the legacy link still verifies.
 */
function sanitizePaymentToken(raw: string | null): string | null {
  if (!raw) return null
  const end = raw.indexOf('?')
  const cleaned = (end === -1 ? raw : raw.slice(0, end)).trim()
  return cleaned || null
}

async function connectVoucherToRouter(
  voucherCode: string,
  handoffToken: string,
  branchSlug: string,
  portalKey: string,
): Promise<void> {
  const handoff = await publicVoucherService.handoff({
    voucher_code: voucherCode,
    handoff_token: handoffToken,
    branch_slug: branchSlug,
    portal_key: portalKey,
  })
  if (!handoff.router_login_url) {
    throw new Error('Router login endpoint is not available')
  }
  const loginUrl = parseAllowedRouterLoginUrl(handoff.router_login_url)
  submitToRouter(
    loginUrl,
    handoff.username,
    handoff.password,
    buildStatusDestination(handoff.status_token),
  )
}

const BRANCH_SLUG_RE = /^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$/
const PORTAL_KEY_RE = /^[a-z0-9]{32}$/

/**
 * Branch portal (`/:branchSlug/:portalKey`) - the page a hotspot client is
 * redirected to. Both path segments are validated by the backend together.
 *
 * It shows ONLY the plans assigned to that branch. Because the URL carries a
 * branch portal identity, this is the customer view: the header hides the
 * admin Login button (see `MainLayout`). The bare `/` route is owner view.
 */
export function BranchPortalPage() {
  const {
    branchSlug: rawBranchSlug,
    portalKey: rawPortalKey,
    paymentRef: routePaymentRef,
    paymentToken: routePaymentToken,
  } = useParams<{
    branchSlug: string
    portalKey: string
    paymentRef?: string
    paymentToken?: string
  }>()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()

  const branchSlug = (rawBranchSlug ?? '').trim().toLowerCase()
  const portalKey = (rawPortalKey ?? '').trim().toLowerCase()
  const isValidBranch =
    BRANCH_SLUG_RE.test(branchSlug) && PORTAL_KEY_RE.test(portalKey)
  const [pendingPayment] = useState(() =>
    readPendingPayment(
      isValidBranch ? { branchSlug, portalKey } : null,
    ),
  )
  // ExpressPay appends ?order-id=<ref>&token=<ws_token> to the return URL, so
  // the signed context comes from the path; query params are legacy fallbacks.
  const queryPaymentToken = searchParams.get('payment_token')
  const paymentRef =
    routePaymentRef ??
    searchParams.get('payment_ref') ??
    searchParams.get('order-id') ??
    pendingPayment?.reference ??
    ''
  const paymentToken =
    routePaymentToken ??
    sanitizePaymentToken(queryPaymentToken) ??
    pendingPayment?.paymentToken ??
    ''
  const [rememberedMac] = useState(() => readLastPortalMac())
  const macHint =
    searchParams.get('mac') ?? pendingPayment?.mac ?? rememberedMac ?? ''
  const hasPaymentReturn = Boolean(
    routePaymentRef ||
      routePaymentToken ||
      searchParams.get('order-id') ||
      searchParams.get('payment_ref') ||
      pendingPayment?.reference,
  )
  const allowPortalBrowse = searchParams.get('buy') === '1'
  // An already-connected customer visiting the branch portal should land on
  // their live status page instead of the package picker. Payment returns are
  // excluded so the polling flow can finish provisioning first.
  useEffect(() => {
    if (!isValidBranch || hasPaymentReturn || allowPortalBrowse) return
    let cancelled = false
    const controller = new AbortController()
    publicSessionService
      .get(macHint || undefined, controller.signal)
      .then((session) => {
        if (cancelled) return
        if (session.status === 'ACTIVE' || session.live) {
          navigate('/status', { replace: true })
        }
      })
      .catch(() => {
        // 401 means no active customer cookie: normal portal entry.
      })
    return () => {
      cancelled = true
      controller.abort()
    }
  }, [allowPortalBrowse, hasPaymentReturn, isValidBranch, macHint, navigate])
  const {
    portalToken,
    branchId,
    macAddress,
    isLoading: isContextLoading,
    error: contextError,
  } = usePortalContext(
    isValidBranch ? branchSlug : null,
    isValidBranch ? portalKey : null,
    macHint,
  )
  useEffect(() => {
    if (isValidBranch) {
      rememberPortalBranch({
        branchId: branchId ?? undefined,
        branchSlug,
        portalKey,
      })
    }
  }, [isValidBranch, branchId, branchSlug, portalKey])
  useEffect(() => {
    if (macAddress) rememberPortalMac(macAddress)
  }, [macAddress])

  const [paymentState, setPaymentState] = useState<
    'idle' | 'pending' | 'connecting' | 'done' | 'error'
  >('idle')
  const [paymentError, setPaymentError] = useState<string | null>(null)

  const [buyingPlanId, setBuyingPlanId] = useState<number | null>(null)
  const [selectedPlan, setSelectedPlan] = useState<PublicPlan | null>(null)
  const [buyError, setBuyError] = useState<string | null>(null)
  const [claimedVoucherCode, setClaimedVoucherCode] = useState<string | null>(
    null,
  )
  const [claimedHandoffToken, setClaimedHandoffToken] = useState<string | null>(
    null,
  )
  const [isConnecting, setIsConnecting] = useState(false)
  const [connectError, setConnectError] = useState<string | null>(null)
  const [switchInfo, setSwitchInfo] = useState<SwitchRequiredInfo | null>(null)
  const [switchError, setSwitchError] = useState<string | null>(null)
  const [isSwitching, setIsSwitching] = useState(false)

  // `null` = no branch in the URL; the hook then stays idle.
  const { plans, isLoading, error } = usePublicPlans(
    isValidBranch ? branchSlug : null,
    isValidBranch ? portalKey : null,
  )

  /** Buy asks for the MoMo number first; checkout starts from the dialog. */
  function openCheckout(plan: PublicPlan) {
    if (!portalToken || isContextLoading || buyingPlanId !== null) return
    setBuyError(null)
    setClaimedVoucherCode(null)
    setClaimedHandoffToken(null)
    setConnectError(null)
    setIsConnecting(false)
    setSelectedPlan(plan)
  }

  function closeCheckout() {
    if (buyingPlanId !== null || isConnecting) return
    setSelectedPlan(null)
    setBuyError(null)
    setClaimedVoucherCode(null)
    setClaimedHandoffToken(null)
    setConnectError(null)
    setIsConnecting(false)
  }

  async function handleRequestOtp(phone: string) {
    if (!selectedPlan || !portalToken) return
    await publicPlanService.requestTrialOtp({
      phone,
      plan_id: selectedPlan.id,
      branch_slug: branchSlug,
      portal_key: portalKey,
      portal_token: portalToken,
    })
  }

  async function handleVerifyOtp(phone: string, code: string) {
    if (!selectedPlan) return
    const result = await publicPlanService.verifyTrialOtp({
      phone,
      plan_id: selectedPlan.id,
      branch_slug: branchSlug,
      portal_key: portalKey,
      code,
    })
    if (!result.verified) {
      throw new Error('Invalid or expired verification code.')
    }
  }

  async function handlePay(phone: string) {
    if (!selectedPlan || !portalToken || buyingPlanId !== null) return

    setBuyError(null)
    setBuyingPlanId(selectedPlan.id)

    try {
      const result = await publicPlanService.purchase({
        plan_id: selectedPlan.id,
        portal_token: portalToken,
        branch_slug: branchSlug,
        portal_key: portalKey,
        // Named by the customer and stored on the ledger row: the webhook
        // uses it to SMS the voucher code after payment.
        phone,
      })
      if (result.voucher_code) {
        // Free-trial claim: the voucher is already provisioned and the
        // response carries the one-time handoff used once the customer taps
        // OK to auto-connect this device.
        setClaimedVoucherCode(result.voucher_code)
        setClaimedHandoffToken(result.handoff_token ?? null)
        setBuyingPlanId(null)
        return
      }
      if (!result.checkout_url) {
        setBuyError('Could not start the payment. Please try again.')
        setBuyingPlanId(null)
        return
      }
      const returnMac = macAddress ?? macHint
      if (result.payment_token && returnMac) {
        savePendingPayment({
          branchId: branchId ?? undefined,
          branchSlug,
          portalKey,
          mac: returnMac,
          reference: result.reference,
          paymentToken: result.payment_token,
        })
      } else {
        clearPendingPayment()
      }
      // Hand the customer to ExpressPay; the webhook provisions the voucher.
      window.location.assign(result.checkout_url)
    } catch (cause) {
      setBuyError(purchaseErrorMessage(cause))
      setBuyingPlanId(null)
    }
  }

  /**
   * Called when the customer taps OK on the claimed free-trial voucher.
   * Exchanges the handoff token for router credentials and posts the hotspot
   * login form so the device gets internet immediately.
   */
  function handleSwitchRequired(info: SwitchRequiredInfo) {
    setSwitchInfo(info)
    setSwitchError(null)
    setIsSwitching(false)
  }

  async function handleSwitchDevice(
    voucherCode: string,
    switchSecret: string,
  ) {
    if (!portalToken || isSwitching) return
    setSwitchError(null)
    setIsSwitching(true)
    try {
      const result = await publicVoucherService.switchDevice({
        voucher_code: voucherCode,
        switch_secret: switchSecret,
        portal_token: portalToken,
        branch_slug: branchSlug,
        portal_key: portalKey,
      })
      if (!result.handoff_token) {
        throw new Error('Missing handoff token')
      }
      await connectVoucherToRouter(
        voucherCode,
        result.handoff_token,
        branchSlug,
        portalKey,
      )
      setSwitchInfo(null)
      setIsSwitching(false)
    } catch (cause) {
      setSwitchError(switchErrorMessage(cause))
      setIsSwitching(false)
    }
  }

  async function handleConnectClaimed() {
    if (!claimedVoucherCode || isConnecting) return
    if (!claimedHandoffToken) {
      setConnectError(
        'Could not connect automatically. Type your voucher code on the portal to get online.',
      )
      return
    }
    setConnectError(null)
    setIsConnecting(true)
    try {
      await connectVoucherToRouter(
        claimedVoucherCode,
        claimedHandoffToken,
        branchSlug,
        portalKey,
      )
    } catch (cause) {
      const reason =
        cause instanceof Error &&
        !(cause instanceof ApiError) &&
        cause.message
          ? cause.message
          : 'Could not connect automatically.'
      setConnectError(
        `${reason} Type your voucher code on the portal to get online.`,
      )
      setIsConnecting(false)
    }
  }

  useEffect(() => {
    if (!isValidBranch || !paymentRef || !paymentToken) return
    let cancelled = false
    let timer: number | undefined
    let attempts = 0

    const poll = async () => {
      if (cancelled) return
      try {
        const result = await publicVoucherService.paymentStatus(
          paymentRef,
          paymentToken,
        )
        if (cancelled) return
        if (result.status === 'failed') {
          clearPendingPayment()
          setPaymentState('error')
          setPaymentError(
            result.message ?? 'Payment was not completed. Please try again.',
          )
          return
        }
        if (result.status === 'paid' && result.voucher_code && result.handoff_token) {
          setPaymentState('connecting')
          try {
            await connectVoucherToRouter(
              result.voucher_code,
              result.handoff_token,
              branchSlug,
              portalKey,
            )
            clearPendingPayment()
            if (!cancelled) setPaymentState('done')
          } catch (cause) {
            if (cancelled) return
            const reason =
              cause instanceof Error && cause.message
                ? cause.message
                : 'Could not connect automatically.'
            setPaymentState('error')
            setPaymentError(
              `${reason} Check your SMS for the voucher code and type it on the portal.`,
            )
          }
          return
        }
        setPaymentState('pending')
        attempts += 1
        if (attempts >= 45) {
          setPaymentState('error')
          setPaymentError(
            'Payment is taking longer than expected. Check your SMS for the voucher code, or refresh this page to keep checking.',
          )
          return
        }
        timer = window.setTimeout(() => void poll(), 2000)
      } catch {
        if (cancelled) return
        attempts += 1
        if (attempts >= 45) {
          setPaymentState('error')
          setPaymentError(
            'Could not confirm the payment right now. Check your SMS for the voucher code.',
          )
          return
        }
        timer = window.setTimeout(() => void poll(), 2500)
      }
    }

    setPaymentState('pending')
    setPaymentError(null)
    void poll()
    return () => {
      cancelled = true
      if (timer !== undefined) window.clearTimeout(timer)
    }
  }, [isValidBranch, branchSlug, portalKey, paymentRef, paymentToken])

  // A malformed portal URL is not a catalogue: send the visitor to the
  // root portal instead of rendering an empty branch page.
  if (!isValidBranch) return <Navigate to="/" replace />

  return (
    <section aria-labelledby="bundles-heading">
      <h1
        id="bundles-heading"
        className="m-0 text-[22px] md:text-[27px] xl:text-[27px] font-bold font-display text-white"
      >
        Available Access Bundles
      </h1>

      <a
        href="https://data.kubifa.com"
        target="_blank"
        rel="noreferrer noopener"
        className="group relative mt-5 block overflow-hidden rounded-2xl bg-black text-white shadow-sm"
      >
        <img
          src="/data-kubifa-banner.png"
          alt="Kubifa data bundles"
          className="h-72 md:h-72 xl:h-80 w-full object-cover object-top opacity-70 transition duration-300 group-hover:scale-[1.03]"
        />
        <span className="absolute inset-0 bg-gradient-to-r from-black/90 via-black/60 to-transparent" />
        <span className="absolute inset-0 flex flex-col justify-center gap-1 px-5 py-4 sm:px-7">
          <span className={` ${styles.text.h1} !text-white !text-[30px] md:!text-[40px]  xl:!text-[54px]`}>
            Buy your telecom data from here
          </span>
          <span className={`!text-white/70 ${styles.text.hint} !text-[13px] md:!text-[14px] xl:!text-[20px]`}>
            MTN &middot; Telecel &middot; AT &mdash; instant delivery
          </span>
          <span className={`mt-2 inline-flex w-fit items-center gap-1 rounded-full bg-[#facc15] px-3 py-1.5 font-bold text-black ${styles.text.hint} !text-[12px] md:!text-[14px] xl:!text-[18px]`}>
            Visit data.kubifa.com &rarr;
          </span>
        </span>
      </a>

      {/* Voucher takes the full first row; the bundles follow below it. */}
      <div className="mt-6 grid gap-5">
        <VoucherCard
          portalToken={portalToken}
          branchSlug={branchSlug}
          portalKey={portalKey}
          onSwitchRequired={handleSwitchRequired}
          variant="dark"
        />
        {portalToken ? (
          <VoucherSwitchCard
            portalToken={portalToken}
            info={switchInfo}
            isSwitching={isSwitching}
            error={switchError}
            onSwitch={handleSwitchDevice}
            onClose={() => {
              if (isSwitching) return
              setSwitchInfo(null)
              setSwitchError(null)
            }}
          />
        ) : null}

        {contextError || error ? (
          <p role="alert" className={styles.form.notice}>
            {contextError || error}
          </p>
        ) : isLoading || isContextLoading ? (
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
                canBuy={Boolean(portalToken) && !isContextLoading}
                variant="dark"
              />
            ))}
          </ul>
        ) : (
          <NoPlansNotice />
        )}
      </div>

      <PlanPurchaseModal
        key={`${selectedPlan?.id ?? 'closed'}:${claimedVoucherCode ?? ''}`}
        plan={selectedPlan}
        isBusy={buyingPlanId !== null}
        error={buyError}
        claimedVoucherCode={claimedVoucherCode}
        isConnecting={isConnecting}
        connectError={connectError}
        onConnect={handleConnectClaimed}
        onClose={closeCheckout}
        onPay={handlePay}
        onRequestOtp={handleRequestOtp}
        onVerifyOtp={handleVerifyOtp}
      />

      {paymentState !== 'idle' ? (
        <ModelBase
          open
          title={
            paymentState === 'error'
              ? 'Payment status'
              : paymentState === 'connecting'
                ? 'Connecting you...'
                : paymentState === 'done'
                  ? 'You are connected'
                  : 'Confirming your payment...'
          }
          description={
            paymentState === 'pending'
              ? 'Please wait while we confirm your payment and connect this device.'
              : undefined
          }
          titleId="payment-status-title"
          onClose={() => {
            if (paymentState === 'pending' || paymentState === 'connecting') return
            setPaymentState('idle')
            setPaymentError(null)
          }}
          isBusy={paymentState === 'pending' || paymentState === 'connecting'}
          panelClassName="max-w-md"
          variant="dark"
        >
          <div className="grid gap-4">
            {paymentState === 'error' ? (
              <>
                <p role="alert" className={styles.form.notice}>
                  {paymentError}
                </p>
                <button
                  type="button"
                  className={`inline-flex w-full items-center justify-center rounded-xl px-6 py-4 text-xs font-bold uppercase tracking-[0.08em] text-white disabled:cursor-not-allowed disabled:opacity-50 ${styles.bg.glass}`}
                  onClick={() => {
                    clearPendingPayment()
                    setPaymentState('idle')
                    setPaymentError(null)
                  }}
                >
                  Close
                </button>
              </>
            ) : (
              <p className={`m-0 !text-white/70 ${styles.text.hint}`}>
                {paymentState === 'connecting'
                  ? 'Payment confirmed. Connecting this device to the hotspot...'
                  : paymentState === 'done'
                    ? 'You are now online.'
                    : 'Confirming payment, provisioning your voucher and preparing auto-login...'}
              </p>
            )}
          </div>
        </ModelBase>
      ) : null}
    </section>
  )
}
