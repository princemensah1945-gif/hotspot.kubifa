import { Download, Plus, Search } from 'lucide-react'

import { ThreeDotMenu } from '@/core/ui/threedotmenu'
import type { Plan } from '@/plans/service/planService'
import type { VoucherStatus } from '@/vouchers/service/voucherService'

const fieldClass =
  'w-full rounded-lg border border-[var(--text)] bg-[var(--bg-main)] px-3 py-2.5 text-sm text-[var(--main-dark)] shadow-sm transition focus:border-[var(--accent)] focus:outline-none'

interface VoucherTableMenuProps {
  search: string
  onSearchChange: (value: string) => void
  plans: Plan[]
  planFilter: string
  onPlanFilterChange: (value: string) => void
  statusFilter: string
  onStatusFilterChange: (value: string) => void
  onGenerate: () => void
  onExport: () => void
}

const STATUS_OPTIONS: { value: VoucherStatus; label: string }[] = [
  { value: 'IN_USE', label: 'In Use' },
  { value: 'USED', label: 'Used' },
  { value: 'EXPIRED', label: 'Expired' },
  { value: 'UNUSED', label: 'Unused' },
  { value: 'LOCKED', label: 'Locked' },
  { value: 'VOID', label: 'Void' },
]

export function VoucherTableMenu({
  search,
  onSearchChange,
  plans,
  planFilter,
  onPlanFilterChange,
  statusFilter,
  onStatusFilterChange,
  onGenerate,
  onExport,
}: VoucherTableMenuProps) {
  return (
    <ThreeDotMenu label="Voucher table options" panelClassName="w-72">
      {(close) => (
        <>
          <label
            className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="voucher-search"
          >
            Search vouchers
          </label>
          <div className="relative mt-1.5">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--muted)]"
              aria-hidden="true"
            />
            <input
              id="voucher-search"
              type="search"
              value={search}
              autoFocus
              placeholder="Search by code, secret, batch or plan…"
              onChange={(event) => onSearchChange(event.target.value)}
              className={`${fieldClass} pl-9`}
            />
          </div>

          <label
            className="mt-4 block text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="voucher-plan-filter"
          >
            Filter by plan
          </label>
          <select
            id="voucher-plan-filter"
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

          <label
            className="mt-4 block text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="voucher-status-filter"
          >
            Filter by status
          </label>
          <select
            id="voucher-status-filter"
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

          <div className="mt-4 grid gap-2">
            <button
              type="button"
              onClick={() => {
                close()
                onGenerate()
              }}
              className="inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--accent)] px-3 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              Generate Batch
            </button>
            <button
              type="button"
              onClick={() => {
                close()
                onExport()
              }}
              className="inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--text)] px-3 py-2.5 text-sm font-semibold text-[var(--main-dark)] transition hover:border-[var(--accent)] hover:text-[var(--accent)]"
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              Export CSV
            </button>
          </div>
        </>
      )}
    </ThreeDotMenu>
  )
}
