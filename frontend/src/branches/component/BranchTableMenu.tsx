import { Plus, RefreshCw, Search } from 'lucide-react'

import type { BranchStatusFilter } from '@/branches/hook/useBranches'
import { ThreeDotMenu } from '@/core/ui/threedotmenu'

interface BranchTableMenuProps {
  search: string
  onSearchChange: (value: string) => void
  statusFilter: BranchStatusFilter
  onStatusFilterChange: (value: BranchStatusFilter) => void
  onAdd: () => void
  onRefresh: () => void
  isRefreshing: boolean
}

const fieldClass =
  'w-full rounded-lg border border-[var(--text)] bg-[var(--bg-main)] px-3 py-2.5 text-sm text-[var(--main-dark)] shadow-sm transition placeholder:text-[color-mix(in_srgb,var(--muted)_60%,transparent)] focus:border-[var(--accent)] focus:outline-none'

export function BranchTableMenu({
  search,
  onSearchChange,
  statusFilter,
  onStatusFilterChange,
  onAdd,
  onRefresh,
  isRefreshing,
}: BranchTableMenuProps) {
  return (
    <ThreeDotMenu label="Branch table options" panelClassName="w-72">
      {(close) => (
        <>
          <label
            className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="branch-search"
          >
            Search branches
          </label>
          <div className="relative mt-1.5">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--muted)]"
              aria-hidden="true"
            />
            <input
              id="branch-search"
              type="search"
              value={search}
              autoFocus
              placeholder="Search branches…"
              onChange={(event) => onSearchChange(event.target.value)}
              className={`${fieldClass} pl-9`}
            />
          </div>

          <label
            className="mt-4 block text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="branch-status"
          >
            Status
          </label>
          <select
            id="branch-status"
            value={statusFilter}
            onChange={(event) =>
              onStatusFilterChange(event.target.value as BranchStatusFilter)
            }
            className={`${fieldClass} mt-1.5`}
          >
            <option value="all">All Branches</option>
            <option value="active">Active only</option>
            <option value="inactive">Inactive only</option>
          </select>

          <div className="mt-4 grid gap-2">
            <button
              type="button"
              onClick={() => {
                close()
                onAdd()
              }}
              className="inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--accent)] px-3 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              Add Branch
            </button>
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
