/** Reusable status pill for tables and cards. */

export type StatusTone =
  | 'active'
  | 'inactive'
  | 'unknown'
  | 'pending'
  | 'danger'
  | 'inuse'

const STATUS_TONES: Record<StatusTone, string> = {
  active:
    'bg-[color-mix(in_srgb,var(--accent)_14%,white)] text-[color-mix(in_srgb,var(--accent)_70%,black)]',
  inuse:
    'bg-[color-mix(in_srgb,var(--pending)_10%,white)] text-[color-mix(in_srgb,var(--pending)_85%,black)]',
  inactive: 'bg-[var(--bg-soft)] text-[var(--muted)]',
  unknown:
    'bg-[var(--bg-soft)] text-[var(--muted)] ring-1 ring-inset ring-[color-mix(in_srgb,var(--muted)_25%,transparent)]',
  pending:
    'bg-[color-mix(in_srgb,var(--pending)_16%,white)] text-[color-mix(in_srgb,var(--pending)_70%,black)]',
  danger:
    'bg-[color-mix(in_srgb,var(--danger)_14%,white)] text-[color-mix(in_srgb,var(--danger)_75%,black)]',
}

const STATUS_BASE =
  'inline-flex items-center whitespace-nowrap rounded-full px-2.5 py-1 text-[10px] xl:text-[11px] font-semibold uppercase tracking-[0.06em]'

export interface StatusBadgeProps {
  label: string
  tone?: StatusTone
  className?: string
}

export function StatusBadge({ label, tone = 'active', className = '' }: StatusBadgeProps) {
  return (
    <span className={`${STATUS_BASE} ${STATUS_TONES[tone]} ${className}`}>
      {label}
    </span>
  )
}
