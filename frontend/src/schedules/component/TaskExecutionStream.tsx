/** WhatsApp-style one-sided timeline of sanitized Celery execution events. */

import type { CSSProperties } from 'react'

import { styles } from '@/core/global_theme/styles'
import type {
  TaskExecutionEvent,
  TaskRunStatus,
} from '@/schedules/service/scheduleService'
import {
  formatDurationMs,
  formatUtcTimestamp,
} from '@/schedules/utils/format'

export interface TaskExecutionStreamProps {
  events: TaskExecutionEvent[]
  isLoading?: boolean
  statusFilter?: TaskRunStatus | null
  onClearFilter?: () => void
}

interface BubbleStyle {
  label: string
  background: string
  text: string
}

const STATUS_STYLES: Record<TaskRunStatus, BubbleStyle> = {
  STARTED: {
    label: 'STARTED / IN MOTION',
    background: 'color-mix(in srgb, var(--pending) 20%, white)',
    text: 'color-mix(in srgb, var(--pending) 72%, black)',
  },
  SUCCESS: {
    label: 'SUCCESS',
    background: 'color-mix(in srgb, var(--success) 18%, white)',
    text: 'color-mix(in srgb, var(--success) 68%, black)',
  },
  FAILURE: {
    label: 'FAILURE',
    background: 'color-mix(in srgb, var(--danger) 16%, white)',
    text: 'color-mix(in srgb, var(--danger) 78%, black)',
  },
}

function bubbleMessage(event: TaskExecutionEvent): string {
  if (event.status === 'STARTED') return 'Task is currently running...'
  if (event.status === 'FAILURE') {
    return event.error_message || event.error_type || 'Task failed.'
  }
  return event.safe_summary || 'Task completed.'
}

function bubbleMeta(event: TaskExecutionEvent): string {
  const duration =
    event.status === 'STARTED' && event.duration_ms === null
      ? 'in progress...'
      : formatDurationMs(event.duration_ms)
  const outcome =
    event.status === 'FAILURE'
      ? `error_type: ${event.error_type || 'TaskError'}`
      : `summary: ${event.safe_summary || (event.status === 'STARTED' ? 'in progress...' : '—')}`
  return [
    `duration: ${duration}`,
    outcome,
    `triggered_by: ${event.triggered_by}`,
    `queue: ${event.queue || '—'}`,
    `task_id: ${event.task_id}`,
  ].join(' · ')
}

function bubbleStyle(status: TaskRunStatus): CSSProperties {
  const tone = STATUS_STYLES[status]
  return {
    borderRadius: '4px',
    backgroundColor: tone.background,
    color: tone.text,
  }
}

export function TaskExecutionStream({
  events,
  isLoading = false,
  statusFilter = null,
  onClearFilter,
}: TaskExecutionStreamProps) {
  return (
    <section className="rounded-2xl bg-[var(--bg-main)] shadow-none">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
        <div>
          <h2 className={`m-0 ${styles.table.title}`}>
            Task Execution Stream (Audit Bubbles)
          </h2>
          <p className={`m-0 mt-1 ${styles.text.hint}`}>
            Newest task events first · timestamps in UTC
          </p>
        </div>
        {statusFilter ? (
          <button
            type="button"
            onClick={onClearFilter}
            className="inline-flex items-center gap-2 rounded-full bg-[color-mix(in_srgb,var(--accent)_10%,white)] px-3 py-1.5 text-[11px] font-semibold text-[var(--accent)] transition hover:bg-[color-mix(in_srgb,var(--accent)_18%,white)]"
          >
            Showing: {statusFilter} only · Clear filter
          </button>
        ) : (
          <span className="inline-flex items-center rounded-full border border-[var(--text)] bg-[var(--bg-soft)] px-3 py-1.5 text-[11px] font-medium text-[var(--muted)]">
            Yellow = Started · Green = Success · Red = Failure
          </span>
        )}
      </div>

      <div
        className="max-h-[640px] space-y-3 overflow-y-auto overscroll-contain px-5 pb-5 pr-3"
        aria-label="Task execution stream"
      >
        {isLoading && events.length === 0 ? (
          <div className="h-24 animate-pulse rounded-[4px] bg-[var(--bg-soft)]" />
        ) : null}

        {!isLoading && events.length === 0 ? (
          <div className="rounded-[4px] bg-[var(--bg-soft)] px-4 py-8 text-center text-sm text-[var(--muted)]">
            {statusFilter
              ? `No ${statusFilter.toLowerCase()} tasks found in the recent window.`
              : 'No task executions recorded yet.'}
          </div>
        ) : null}

        {events.map((event) => {
          const tone = STATUS_STYLES[event.status]
          return (
            <article
              key={event.task_id}
              className="px-4 py-3.5"
              style={bubbleStyle(event.status)}
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="m-0 break-all font-mono text-[13px] font-bold">
                    {event.task_name}
                  </p>
                  <p className="m-0 mt-1 text-[13px] font-semibold">
                    {tone.label} — {bubbleMessage(event)}
                  </p>
                </div>
                <time
                  className="shrink-0 font-mono text-[11px] opacity-80"
                  dateTime={event.started_at}
                >
                  {formatUtcTimestamp(event.started_at)}
                </time>
              </div>
              <p className="m-0 mt-2 break-words font-mono text-[11px] leading-relaxed opacity-80">
                {bubbleMeta(event)}
              </p>
            </article>
          )
        })}
      </div>
    </section>
  )
}
