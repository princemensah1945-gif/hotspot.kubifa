/** Recharts revenue line with a 7D / 30D toggle. */

import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { styles } from '@/core/global_theme/styles'
import type {
  RevenueTrendPoint,
  TrendRange,
} from '@/dashboard/service/dashboardService'

export interface RevenueTrendProps {
  points: RevenueTrendPoint[]
  range: TrendRange
  onRangeChange: (value: TrendRange) => void
  isLoading?: boolean
}

function formatDay(value: string): string {
  const [year, month, day] = value.split('-').map(Number)
  if (!year || !month || !day) return value
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    timeZone: 'UTC',
  })
}

export function RevenueTrend({
  points,
  range,
  onRangeChange,
  isLoading = false,
}: RevenueTrendProps) {
  const data = points.map((point) => ({
    ...point,
    label: formatDay(point.date),
  }))

  return (
    <section className="flex h-full min-h-[360px] flex-col rounded-2xl bg-[var(--bg-main)] p-5 shadow-sm">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className={`m-0 ${styles.table.title}`}>Revenue Trend</h2>
          <p className={`m-0 ${styles.text.h5}`}>
            Successful payments grouped by day
          </p>
        </div>
        <div
          className="flex items-center gap-1 rounded-lg bg-[var(--bg-soft)] p-1"
          role="group"
          aria-label="Revenue trend range"
        >
          {(['7D', '30D'] as TrendRange[]).map((option) => (
            <button
              key={option}
              type="button"
              onClick={() => onRangeChange(option)}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                range === option
                  ? 'bg-[var(--accent)] text-white'
                  : 'text-[var(--muted)] hover:text-[var(--main-dark)]'
              }`}
            >
              {option}
            </button>
          ))}
        </div>
      </header>

      <div className="mt-4 min-h-[280px] w-full flex-1">
        {isLoading && data.length === 0 ? (
          <div className="h-full w-full animate-pulse rounded-lg bg-[var(--bg-soft)]" />
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" vertical={false} />
              <XAxis
                dataKey="label"
                tickLine={false}
                axisLine={false}
                minTickGap={24}
                tick={{ fontSize: 11, fill: '#6b7280' }}
              />
              <YAxis
                tickLine={false}
                axisLine={false}
                width={44}
                tick={{ fontSize: 11, fill: '#6b7280' }}
                tickFormatter={(value) => String(value)}
              />
              <Tooltip
                formatter={(value) => [
                  `GHS ${Number(value).toFixed(2)}`,
                  'Revenue',
                ]}
                labelFormatter={(label) => String(label)}
                contentStyle={{
                  borderRadius: 10,
                  border: '1px solid #e5e7eb',
                  fontSize: 12,
                }}
              />
              <Line
                type="monotone"
                dataKey="amount"
                stroke="#10b981"
                strokeWidth={2.5}
                dot={false}
                activeDot={{ r: 4 }}
              />
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>
    </section>
  )
}
