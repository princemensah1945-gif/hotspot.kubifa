/** Filters + refresh for the incident table, mirroring the branch table menu. */

import { RefreshCw } from 'lucide-react'

import { ThreeDotMenu } from '@/core/ui/threedotmenu'
import {
  alertSources,
  type AlertRange,
  type AlertSeverity,
} from '@/alerts/service/alertService'

interface AlertTableMenuProps {
  severity: AlertSeverity | ''
  onSeverityChange: (value: AlertSeverity | '') => void
  source: string
  onSourceChange: (value: string) => void
  range: AlertRange
  onRangeChange: (value: AlertRange) => void
  onRefresh: () => void
  isRefreshing: boolean
}

const fieldClass =
  'w-full rounded-lg border border-[var(--text)] bg-[var(--bg-main)] px-3 py-2.5 text-sm text-[var(--main-dark)] shadow-sm transition focus:border-[var(--accent)] focus:outline-none'

export function AlertTableMenu({
  severity,
  onSeverityChange,
  source,
  onSourceChange,
  range,
  onRangeChange,
  onRefresh,
  isRefreshing,
}: AlertTableMenuProps) {
  return (
    <ThreeDotMenu label="Alert table options" panelClassName="w-72">
      {(close) => (
        <>
          <label
            className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="alert-severity"
          >
            Severity
          </label>
          <select
            id="alert-severity"
            value={severity}
            onChange={(event) =>
              onSeverityChange(event.target.value as AlertSeverity | '')
            }
            className={`${fieldClass} mt-1.5`}
          >
            <option value="">All severities</option>
            <option value="CRITICAL">Critical</option>
            <option value="WARNING">Warning</option>
            <option value="INFO">Info</option>
          </select>

          <label
            className="mt-4 block text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="alert-source"
          >
            Source
          </label>
          <select
            id="alert-source"
            value={source}
            onChange={(event) => onSourceChange(event.target.value)}
            className={`${fieldClass} mt-1.5`}
          >
            <option value="">All sources</option>
            {alertSources.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>

          <label
            className="mt-4 block text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="alert-range"
          >
            Range
          </label>
          <select
            id="alert-range"
            value={range}
            onChange={(event) => onRangeChange(event.target.value as AlertRange)}
            className={`${fieldClass} mt-1.5`}
          >
            <option value="all">All time</option>
            <option value="today">Today</option>
            <option value="7d">Last 7 days</option>
            <option value="30d">Last 30 days</option>
          </select>

          <div className="mt-4 grid gap-2">
            <button
              type="button"
              onClick={() => {
                close()
                onRefresh()
              }}
              className="inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--text)] px-3 py-2.5 text-sm font-semibold text-[var(--main-dark)] transition hover:border-[var(--accent)] hover:text-[var(--accent)]"
            >
              <RefreshCw
                className={`h-4 w-4 ${isRefreshing ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
              Refresh
            </button>
          </div>
        </>
      )}
    </ThreeDotMenu>
  )
}
