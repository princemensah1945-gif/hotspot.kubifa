import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useState } from 'react'

import { styles } from '@/core/global_theme/styles'
import { FinanceStats } from '@/finance/component/FinanceStats'
import { FinanceTableMenu } from '@/finance/component/FinanceTableMenu'
import { LedgerTable } from '@/finance/component/LedgerTable'
import { useFinance } from '@/finance/hook/useFinance'
import { useFinancePlans } from '@/finance/hook/useFinancePlans'
import type { FinancePeriod, LedgerStatus } from '@/finance/service/financeService'

export function FinancePage() {
  const [statusFilter, setStatusFilter] = useState('')
  const [planFilter, setPlanFilter] = useState('')
  const [period, setPeriod] = useState<FinancePeriod>('today')
  const [periodStart, setPeriodStart] = useState('')
  const [periodEnd, setPeriodEnd] = useState('')
  const [search, setSearch] = useState('')

  const {
    entries,
    metrics,
    total,
    page,
    pageSize,
    isLoading,
    error,
    setPage,
    refresh,
  } = useFinance({
    status: statusFilter ? (statusFilter as LedgerStatus) : undefined,
    planId: planFilter ? Number(planFilter) : undefined,
    period,
    startDate: periodStart,
    endDate: periodEnd,
    search,
  })

  const plans = useFinancePlans()

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1
  const end = Math.min(page * pageSize, total)

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>Finance</h1>
        <p className={`m-0 ${styles.text.h5}`}>
          Gross revenue · {total} ledger entries in view
        </p>
      </header>

      <FinanceStats metrics={metrics} period={period} />

      <section className="rounded-2xl bg-[var(--bg-main)] shadow-sm">
        <LedgerTable
          entries={entries}
          isLoading={isLoading}
          title="Global Ledger"
          actions={
            <FinanceTableMenu
              search={search}
              onSearchChange={setSearch}
              plans={plans}
              planFilter={planFilter}
              onPlanFilterChange={setPlanFilter}
              statusFilter={statusFilter}
              onStatusFilterChange={setStatusFilter}
              period={period}
              onPeriodChange={setPeriod}
              startDate={periodStart}
              endDate={periodEnd}
              onStartDateChange={setPeriodStart}
              onEndDateChange={setPeriodEnd}
              onRefresh={refresh}
              isRefreshing={isLoading}
            />
          }
          notice={
            error ? (
              <p
                role="alert"
                className="m-0 border-b border-[color-mix(in_srgb,var(--danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,white)] px-5 py-3 text-sm text-[var(--danger)]"
              >
                {error}
              </p>
            ) : null
          }
        />

        <div className="flex flex-col items-center gap-3 border-t border-[var(--text)] px-5 py-4 text-[var(--muted)] sm:flex-row sm:items-center sm:justify-between">
          <p className={`m-0 ${styles.table.Showing}`}>
            Showing {start} to {end} of {total} entries
          </p>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPage(page - 1)}
              disabled={page <= 1 || isLoading}
              aria-label="Previous page"
              className={styles.table.nextforPrev}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </button>
            <span className={styles.table.Showing}>
              Page {page} of {totalPages}
            </span>
            <button
              type="button"
              onClick={() => setPage(page + 1)}
              disabled={page >= totalPages || isLoading}
              aria-label="Next page"
              className={styles.table.nextforPrev}
            >
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </section>
    </div>
  )
}

