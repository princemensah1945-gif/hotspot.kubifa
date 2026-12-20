/** Reusable table row actions: aligned wrapper + semantic icon buttons. */

import type { ButtonHTMLAttributes, ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'

export type ActionTone = 'view' | 'edit' | 'delete' | 'enable' | 'disable'

const ACTION_TONES: Record<ActionTone, string> = {
  view:
    'bg-[var(--accent)] text-white hover:bg-[color-mix(in_srgb,var(--accent)_82%,black)]',
  edit:
    'bg-[var(--pending)] text-white hover:bg-[color-mix(in_srgb,var(--pending)_82%,black)]',
  delete:
    'bg-[var(--danger)] text-white hover:bg-[color-mix(in_srgb,var(--danger)_82%,black)]',
  enable:
    'bg-[var(--success)] text-white hover:bg-[color-mix(in_srgb,var(--success)_82%,black)]',
  disable:
    'bg-[var(--danger)] text-white hover:bg-[color-mix(in_srgb,var(--danger)_82%,black)]',
}

const ACTION_BASE =
  'grid h-7 w-7 place-items-center rounded-md transition disabled:cursor-not-allowed disabled:opacity-50'

export interface TableActionsProps {
  children: ReactNode
  className?: string
}

/** Right-aligned container for a row's action buttons. */
export function TableActions({ children, className = '' }: TableActionsProps) {
  return (
    <div className={`flex items-center justify-end gap-1 ${className}`}>
      {children}
    </div>
  )
}

export interface ActionIconButtonProps
  extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'children' | 'type'> {
  icon: LucideIcon
  /** Accessible name; also used as the tooltip when `title` is omitted. */
  label: string
  tone?: ActionTone
}

/** Square icon button used in table rows (view / edit / delete / toggle). */
export function ActionIconButton({
  icon: Icon,
  label,
  tone = 'view',
  className = '',
  title,
  ...rest
}: ActionIconButtonProps) {
  return (
    <button
      type="button"
      aria-label={label}
      title={title ?? label}
      className={`${ACTION_BASE} ${ACTION_TONES[tone]} ${className}`}
      {...rest}
    >
      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
    </button>
  )
}
