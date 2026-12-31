/** Read-only Schedules & Logs API (`/api/v1/schedules`). */

import { ApiError, apiFetch } from '@/core/api/client'

export type TaskRunStatus = 'STARTED' | 'SUCCESS' | 'FAILURE'
export type ScheduleStatus = TaskRunStatus | 'NEVER'

export interface NightlyPurgeKpi {
  task_name: string
  status: ScheduleStatus
  started_at: string | null
  duration_ms: number | null
}

export interface SchedulesKpis {
  static_schedules: number
  running_now: number
  failed_24h: number
  last_nightly_purge: NightlyPurgeKpi
}

export interface StaticScheduleRow {
  task_name: string
  description: string
  cadence: string
  queue: string
  last_run_at: string | null
  duration_ms: number | null
  status: ScheduleStatus
  safe_summary_or_error: string | null
  supports_force: boolean
}

export interface TaskExecutionEvent {
  task_id: string
  task_name: string
  queue: string | null
  status: TaskRunStatus
  started_at: string
  finished_at: string | null
  duration_ms: number | null
  safe_summary: string | null
  error_type: string | null
  error_message: string | null
  triggered_by: string
}

export interface SchedulesOverview {
  kpis: SchedulesKpis
  schedules: StaticScheduleRow[]
  stream: TaskExecutionEvent[]
}

export interface ScheduleRunResult {
  status: string
  task_name: string
  task_id: string
  queue: string
  force: boolean
  message: string
}

export interface ScheduleOverviewFilters {
  limit?: number
  status?: TaskRunStatus
  taskName?: string
}

export const scheduleService = {
  overview(
    filters: ScheduleOverviewFilters = {},
    signal?: AbortSignal,
  ): Promise<SchedulesOverview> {
    const params = new URLSearchParams()
    if (filters.limit) params.set('limit', String(filters.limit))
    if (filters.status) params.set('status', filters.status)
    if (filters.taskName) params.set('task_name', filters.taskName)
    const query = params.toString()
    return apiFetch<SchedulesOverview>(
      `/schedules/overview${query ? `?${query}` : ''}`,
      { signal },
    )
  },

  runSchedule(
    taskName: string,
    force = false,
  ): Promise<ScheduleRunResult> {
    return apiFetch<ScheduleRunResult>('/schedules/run', {
      method: 'POST',
      body: { task_name: taskName, force },
    })
  },
}

export function scheduleErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong. Please try again.'
}
