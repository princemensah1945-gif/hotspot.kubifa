import { Loader2, Users } from 'lucide-react'

import { styles } from '@/core/global_theme/styles'
import {
  formatDuration,
  formatPrice,
  type PublicPlan,
} from '@/plans/service/publicPlanService'

interface PlanCardProps {
  plan: PublicPlan
  /** Starts checkout for this plan; the page owns the network call. */
  onBuy: (plan: PublicPlan) => void
  isBuying: boolean
  /** False when the page has no MAC (visitor is not on the hotspot). */
  canBuy: boolean
  /** `dark` renders the glass card over the tower background (branch portal). */
  variant?: 'light' | 'dark'
}

/**
 * One purchasable bundle on the public branch portal.
 *
 * Layout mirrors the reference card: name and device allowance on one row
 * (space-between), price, the billing cycle, then a full-width buy button in
 * the same accent colour as the voucher "Activate" button. Speed limits are
 * deliberately not shown on the customer portal.
 */
export function PlanCard({
  plan,
  onBuy,
  isBuying,
  canBuy,
  variant = 'light',
}: PlanCardProps) {
  const deviceLabel = plan.max_devices === 1 ? 'Device' : 'Devices'
  const isFreeTrial = plan.plan_type === 'FREE_TRIAL'
  const isDark = variant === 'dark'

  const cardBg = isDark ? styles.bg.darkBlur : 'bg-[var(--bg-soft)]'
  const titleTone = isDark ? '!text-white' : '!text-[var(--main-dark)]'
  const badgeTone = isDark
    ? 'bg-white/15 text-white'
    : 'bg-[var(--bg-main)] text-[var(--main-dark)]'
  const durationTone = isDark ? '!text-white' : '!text-[var(--main-dark)]'
  const helperTone = isDark ? 'text-white/70' : 'text-[var(--muted)]'

  return (
    <li className={`flex flex-col gap-3 self-start rounded-xl ${cardBg} md:py-5 p-4`}>
      <div className="flex items-start justify-between gap-10">
        <h2 className={`m-0 ${styles.text.h4} ${titleTone}`}>{plan.name}</h2>

        <span
          title="Maximum devices per voucher"
          className={`inline-flex shrink-0 items-center gap-1 rounded-full ${badgeTone} px-2 py-1 text-[11px] font-semibold`}
        >
          <Users className="h-3.5 w-3.5" aria-hidden="true" />
          Max {plan.max_devices} {deviceLabel}
        </span>
      </div>

      <p className="m-0 font-mono text-2xl font-bold leading-none text-[var(--accent)]">
        {isFreeTrial
          ? 'FREE'
          : formatPrice(plan.price_minor, plan.currency)}
      </p>

      <p className={`${styles.text.h4} ${durationTone} !text-[14px] md:!text-[16px] xl:!text-[18px]`}>
        {formatDuration(plan)}
      </p>

      <button
        type="button"
        onClick={() => onBuy(plan)}
        disabled={!canBuy || isBuying}
        className={
          isDark
            ? `inline-flex w-full items-center justify-center gap-2 rounded-lg px-4 py-3 text-xs font-bold uppercase tracking-[0.08em] text-white disabled:cursor-not-allowed disabled:opacity-50 ${styles.bg.glass}`
            : 'inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-3 text-xs font-bold uppercase tracking-[0.08em] text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)] disabled:cursor-not-allowed disabled:opacity-60'
        }
      >
        {isBuying ? (
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        ) : null}
        {isBuying
          ? isFreeTrial
            ? 'Claiming trial...'
            : 'Starting checkout...'
          : isFreeTrial
            ? 'Claim Free Trial'
            : `Buy ${plan.name}`}
      </button>

      {!canBuy ? (
        <p className={`m-0 text-[11px] ${helperTone}`}>
          Join the hotspot Wi-Fi to {isFreeTrial ? 'claim' : 'buy'} this bundle.
        </p>
      ) : null}
    </li>
  )
}
