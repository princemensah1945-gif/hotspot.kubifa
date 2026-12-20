/** Snooze dialog: picks the suppression window before calling the API. */

import { useEffect, useState } from 'react'

import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import type { Alert } from '@/alerts/service/alertService'

const DURATIONS = [
  { value: 15, label: '15 minutes' },
  { value: 30, label: '30 minutes' },
  { value: 60, label: '1 hour' },
  { value: 240, label: '4 hours' },
  { value: 1440, label: '24 hours' },
] as const

export interface AlertSnoozeModalProps {
  alert: Alert | null
  isBusy?: boolean
  error?: string | null
  onClose: () => void
  onConfirm: (durationMinutes: number) => void
}

export function AlertSnoozeModal({
  alert,
  isBusy = false,
  error = null,
  onClose,
  onConfirm,
}: AlertSnoozeModalProps) {
  const [minutes, setMinutes] = useState(60)

  useEffect(() => {
    if (alert) setMinutes(60)
  }, [alert])

  return (
    <ModelBase
      open={alert !== null}
      title="Snooze incident"
      description={
        alert
          ? `Suppress reminders for "${alert.source}" on this incident.`
          : undefined
      }
      titleId="alert-snooze-title"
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
      <label
        className="block text-[13px] font-medium text-[var(--muted)]"
        htmlFor="alert-snooze-duration"
      >
        Duration
      </label>
      <select
        id="alert-snooze-duration"
        value={minutes}
        onChange={(event) => setMinutes(Number(event.target.value))}
        className={`${styles.form.input} mt-1.5 w-full`}
        disabled={isBusy}
      >
        {DURATIONS.map((duration) => (
          <option key={duration.value} value={duration.value}>
            {duration.label}
          </option>
        ))}
      </select>

      <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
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
          onClick={() => onConfirm(minutes)}
          disabled={isBusy}
          className={styles.button.pending}
        >
          {isBusy ? 'Working…' : 'Snooze'}
        </button>
      </div>
    </ModelBase>
  )
}
