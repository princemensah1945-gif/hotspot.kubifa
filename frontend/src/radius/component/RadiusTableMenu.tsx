/** RADIUS table options menu - mirrors `BranchTableMenu.tsx`. */

import { Plus, RefreshCw, Search } from 'lucide-react'

import { ThreeDotMenu } from '@/core/ui/threedotmenu'

interface RadiusTableMenuProps {
  search: string
  onSearchChange: (value: string) => void
  onAdd: () => void
  onRefresh: () => void
  isRefreshing: boolean
}

const fieldClass =
  'w-full rounded-lg border border-[var(--text)] bg-[var(--bg-main)] px-3 py-2.5 text-sm text-[var(--main-dark)] shadow-sm transition placeholder:text-[color-mix(in_srgb,var(--muted)_60%,transparent)] focus:border-[var(--accent)] focus:outline-none'

export function RadiusTableMenu({
  search,
  onSearchChange,
  onAdd,
  onRefresh,
  isRefreshing,
}: RadiusTableMenuProps) {
  return (
    <ThreeDotMenu label="RADIUS table options" panelClassName="w-72">
      {(close) => (
        <>
          <label
            className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="radius-search"
          >
            Search configurations
          </label>
          <div className="relative mt-1.5">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--muted)]"
              aria-hidden="true"
            />
            <input
              id="radius-search"
              type="search"
              value={search}
              autoFocus
              placeholder="Search by name or server…"
              onChange={(event) => onSearchChange(event.target.value)}
              className={`${fieldClass} pl-9`}
            />
          </div>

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
              New Configuration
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
