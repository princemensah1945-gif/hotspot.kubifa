/** Reusable modal shell: backdrop, dialog panel, header, close button, notice. */

import { X } from 'lucide-react'
import { useEffect, type ReactNode } from 'react'

import { styles } from '../global_theme/styles'

export interface ModelBaseProps {
  /** Controls whether the modal is rendered. */
  open: boolean
  title: string
  /** Optional supporting text under the title. */
  description?: ReactNode
  /** Id used by the dialog's `aria-labelledby`. */
  titleId?: string
  onClose: () => void
  /** Blocks closing (backdrop, X button, Escape) while work is in flight. */
  isBusy?: boolean
  /** Optional banner rendered above the content, e.g. a submit error. */
  notice?: ReactNode
  /** Extra classes appended to the dialog panel. */
  panelClassName?: string
  /** `dark` renders the glass panel over the portal background. */
  variant?: 'light' | 'dark'
  children: ReactNode
}

export function ModelBase({
  open,
  title,
  description,
  titleId,
  onClose,
  isBusy = false,
  notice,
  panelClassName = 'max-w-2xl',
  variant = 'light',
  children,
}: ModelBaseProps) {
  useEffect(() => {
    if (!open) return
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isBusy) onClose()
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [open, isBusy, onClose])

  if (!open) return null

  const isDark = variant === 'dark'
  const panelClass = isDark
    ? `max-h-[70vh] w-full overflow-y-auto rounded-2xl p-5 text-white shadow-panel md:p-7 ${styles.bg.darkBlur}`
    : styles.modal.panel
  const titleClass = isDark
    ? 'm-0 font-display text-xl font-bold text-white md:text-2xl'
    : styles.modal.title
  const descriptionClass = isDark
    ? 'm-0 mt-1 text-base text-white/70'
    : styles.modal.description
  const closeClass = isDark
    ? 'grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-white/15 text-white/70 transition hover:border-white hover:text-white disabled:opacity-50'
    : styles.modal.close

  return (
    <div
      className={styles.modal.overlay}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !isBusy) onClose()
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className={`${panelClass} ${panelClassName}`}
      >
        <header className={styles.modal.header}>
          <div>
            <h2 id={titleId} className={titleClass}>
              {title}
            </h2>
            {description ? (
              <p className={descriptionClass}>{description}</p>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isBusy}
            aria-label="Close dialog"
            className={closeClass}
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </header>

        {notice}

        {children}
      </div>
    </div>
  )
}
