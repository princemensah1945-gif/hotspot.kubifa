/** Confirmation modal for force-running a retention purge schedule. */

import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import type { StaticScheduleRow } from '@/schedules/service/scheduleService'

export interface ScheduleForceRunModalProps {
  open: boolean
  row: StaticScheduleRow | null
  isBusy?: boolean
  error?: string | null
  onClose: () => void
  onConfirm: () => void
}

export function ScheduleForceRunModal({
  open,
  row,
  isBusy = false,
  error = null,
  onClose,
  onConfirm,
}: ScheduleForceRunModalProps) {
  return (
    <ModelBase
      open={open}
      title="Force-run schedule?"
      description="This ignores the retention window and immediately deletes all eligible rows that pass the safety rules."
      titleId="schedule-force-run-title"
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
      {row ? (
        <div className="mb-4 rounded-lg bg-[var(--bg-soft)] px-3 py-2.5">
          <p className={`m-0 break-all font-mono ${styles.table.cellActive}`}>
            {row.task_name}
          </p>
          <p className={`m-0 mt-1 ${styles.table.cellMuted}`}>
            {row.description}
          </p>
          <p className={`m-0 mt-1 font-mono text-[11px] ${styles.table.cellMuted}`}>
            {row.cadence} · {row.queue}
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
          disabled={isBusy || !row}
          className={styles.button.danger}
        >
          {isBusy ? 'Working…' : 'Force run'}
        </button>
      </div>
    </ModelBase>
  )
}
