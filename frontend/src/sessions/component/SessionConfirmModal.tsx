/** Confirmation dialog for the four authoritative session actions. */

import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import type {
  LiveSession,
  SessionAction,
} from '@/sessions/service/sessionService'

const ACTION_COPY: Record<
  SessionAction,
  { title: string; verb: string; confirm: string; tone: 'danger' | 'success' }
> = {
  kickout: {
    title: 'Kick out device?',
    verb: 'kick out',
    confirm: 'Confirm',
    tone: 'danger',
  },
  reset: {
    title: 'Reset session?',
    verb: 'reset',
    confirm: 'Confirm',
    tone: 'danger',
  },
  bypass: {
    title: 'Bypass this device?',
    verb: 'bypass',
    confirm: 'Confirm',
    tone: 'success',
  },
  ban: {
    title: 'Ban this device?',
    verb: 'ban',
    confirm: 'Confirm',
    tone: 'danger',
  },
}

export interface SessionConfirmModalProps {
  open: boolean
  session: LiveSession | null
  action: SessionAction | null
  isBusy?: boolean
  error?: string | null
  onClose: () => void
  onConfirm: () => void
}

export function SessionConfirmModal({
  open,
  session,
  action,
  isBusy = false,
  error = null,
  onClose,
  onConfirm,
}: SessionConfirmModalProps) {
  const copy = action ? ACTION_COPY[action] : ACTION_COPY.kickout
  const confirmClass =
    copy.tone === 'danger' ? styles.button.danger : styles.button.success

  return (
    <ModelBase
      open={open}
      title={copy.title}
      description={`Are you sure you want to ${copy.verb} this device? This will affect their connection immediately.`}
      titleId="session-confirm-title"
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
      {session ? (
        <div className="mb-4 rounded-lg bg-[var(--bg-soft)] px-3 py-2.5">
          <p className={`m-0 ${styles.table.cellActive}`}>
            {session.display_name}
          </p>
          <p className={`m-0 font-mono ${styles.table.cellMuted}`}>
            {session.mac} · {session.host_ip}
          </p>
        </div>
      ) : null}

      <div className="mt-2 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <button
          type="button"
          onClick={onClose}
          disabled={isBusy}
          className={`${styles.button.secondary} !text-gray-500`}
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={isBusy}
          className={confirmClass}
        >
          {isBusy ? 'Working…' : copy.confirm}
        </button>
      </div>
    </ModelBase>
  )
}
