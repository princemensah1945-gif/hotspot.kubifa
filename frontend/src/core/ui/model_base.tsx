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
        className={`${styles.modal.panel} ${panelClassName}`}
      >
        <header className={styles.modal.header}>
          <div>
            <h2 id={titleId} className={styles.modal.title}>
              {title}
            </h2>
            {description ? (
              <p className={styles.modal.description}>{description}</p>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isBusy}
            aria-label="Close dialog"
            className={styles.modal.close}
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
