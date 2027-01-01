import { RefreshCw, Search } from 'lucide-react'

import { ThreeDotMenu } from '@/core/ui/threedotmenu'
import type { Plan } from '@/plans/service/planService'
import type { FinancePeriod, LedgerStatus } from '@/finance/service/financeService'

const fieldClass =
  'w-full rounded-lg border border-[var(--text)] bg-[var(--bg-main)] px-3 py-2.5 text-sm text-[var(--main-dark)] shadow-sm transition focus:border-[var(--accent)] focus:outline-none'

const STATUS_OPTIONS: { value: LedgerStatus; label: string }[] = [
  { value: 'PENDING', label: 'Pending' },
  { value: 'SUCCESS', label: 'Success' },
  { value: 'FAILED', label: 'Failed' },
  { value: 'ALREADY_ACTIVE', label: 'Already active' },
]

const PERIOD_OPTIONS: { value: FinancePeriod; label: string }[] = [
  { value: 'today', label: 'Today' },
  { value: 'week', label: 'This week' },
  { value: 'month', label: 'This month' },
  { value: 'custom', label: 'Custom' },
]

interface FinanceTableMenuProps {
  search: string
  onSearchChange: (value: string) => void
  plans: Plan[]
  planFilter: string
  onPlanFilterChange: (value: string) => void
  statusFilter: string
  onStatusFilterChange: (value: string) => void
  period: FinancePeriod
  onPeriodChange: (value: FinancePeriod) => void
  startDate: string
  endDate: string
  onStartDateChange: (value: string) => void
  onEndDateChange: (value: string) => void
  onRefresh: () => void
  isRefreshing: boolean
}

export function FinanceTableMenu({
  search,
  onSearchChange,
  plans,
  planFilter,
  onPlanFilterChange,
  statusFilter,
  onStatusFilterChange,
  period,
  onPeriodChange,
  startDate,
  endDate,
  onStartDateChange,
  onEndDateChange,
  onRefresh,
  isRefreshing,
}: FinanceTableMenuProps) {
  return (
    <ThreeDotMenu label="Finance table options" panelClassName="w-72">
      {(close) => (
        <>
          <label
            className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="finance-search"
          >
            Search ledger
          </label>
          <div className="relative mt-1.5">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--muted)]"
              aria-hidden="true"
            />
            <input
              id="finance-search"
              type="search"
              value={search}
              autoFocus
              placeholder="Search by reference, MAC, plan, branch or phone…"
              onChange={(event) => onSearchChange(event.target.value)}
              className={`${fieldClass} pl-9`}
            />
          </div>

          <label
            className="mt-4 block text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="finance-period-filter"
          >
            Period
          </label>
          <select
            id="finance-period-filter"
            value={period}
            onChange={(event) =>
              onPeriodChange(event.target.value as FinancePeriod)
            }
            className={`${fieldClass} mt-1.5`}
          >
            {PERIOD_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>

          {period === 'custom' ? (
            <div className="mt-2 grid grid-cols-2 gap-2">
              <label className="text-[10px] font-semibold uppercase tracking-[0.1em] text-[var(--muted)]">
                From
                <input
                  type="date"
                  value={startDate}
                  max={endDate || undefined}
                  onChange={(event) => onStartDateChange(event.target.value)}
                  className={`${fieldClass} mt-1`}
                />
              </label>
              <label className="text-[10px] font-semibold uppercase tracking-[0.1em] text-[var(--muted)]">
                To
                <input
                  type="date"
                  value={endDate}
                  min={startDate || undefined}
                  onChange={(event) => onEndDateChange(event.target.value)}
                  className={`${fieldClass} mt-1`}
                />
              </label>
            </div>
          ) : null}

          <label
            className="mt-4 block text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="finance-status-filter"
          >
            Filter by status
          </label>
          <select
            id="finance-status-filter"
            value={statusFilter}
            onChange={(event) => onStatusFilterChange(event.target.value)}
            className={`${fieldClass} mt-1.5`}
          >
            <option value="">All statuses</option>
            {STATUS_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>

          <label
            className="mt-4 block text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="finance-plan-filter"
          >
            Filter by plan
          </label>
          <select
            id="finance-plan-filter"
            value={planFilter}
            onChange={(event) => onPlanFilterChange(event.target.value)}
            className={`${fieldClass} mt-1.5`}
          >
            <option value="">All plans</option>
            {plans.map((plan) => (
              <option key={plan.id} value={plan.id}>
                {plan.name}
              </option>
            ))}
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

