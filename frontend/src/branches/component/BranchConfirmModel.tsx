/** Branch confirmation dialog (delete / enable / disable) built on ModelBase. */

import type { ReactNode } from 'react'

import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'

export type BranchConfirmTone = 'danger' | 'success' | 'accent'

const CONFIRM_BUTTON: Record<BranchConfirmTone, string> = {
  danger: styles.button.danger,
  success: styles.button.success,
  accent: styles.button.primarySmall,
}

export interface BranchConfirmModelProps {
  open: boolean
  title: string
  /** Short explanation of what will happen. */
  description?: ReactNode
  confirmLabel: string
  cancelLabel?: string
  /** Colour of the confirm button. */
  tone?: BranchConfirmTone
  /** Blocks closing and disables both buttons while work is in flight. */
  isBusy?: boolean
  /** Error message rendered above the buttons. */
  error?: string | null
  onClose: () => void
  onConfirm: () => void
}

export function BranchConfirmModel({
  open,
  title,
  description,
  confirmLabel,
  cancelLabel = 'Cancel',
  tone = 'danger',
  isBusy = false,
  error = null,
  onClose,
  onConfirm,
}: BranchConfirmModelProps) {
  return (
    <ModelBase
      open={open}
      title={title}
      description={description}
      titleId="branch-confirm-model-title"
      onClose={onClose}
      isBusy={isBusy}
      panelClassName="md:max-w-md"
      notice={
        error ? (
          <p role="alert" className={styles.modal.notice}>
            {error}
          </p>
        ) : null
      }
    >
      <div className="mt-2 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <button
          type="button"
          onClick={onClose}
          disabled={isBusy}
          className={`${styles.button.secondary} !text-gray-500`}
        >
          {cancelLabel}
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={isBusy}
          className={CONFIRM_BUTTON[tone]}
        >
          {isBusy ? 'Working…' : confirmLabel}
        </button>
      </div>
    </ModelBase>
  )
}
