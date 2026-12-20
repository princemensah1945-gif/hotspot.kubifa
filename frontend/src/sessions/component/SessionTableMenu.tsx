/**
 * Live Sessions table menu.
 *
 * Mirrors `BranchTableMenu`: the search, filter and refresh controls live in
 * the shared three-dot popover instead of taking header space.
 */

import { RefreshCw, Search } from 'lucide-react'

import { ThreeDotMenu } from '@/core/ui/threedotmenu'
import type { SessionStateFilter } from '@/sessions/service/sessionService'

interface SessionTableMenuProps {
  search: string
  onSearchChange: (value: string) => void
  stateFilter: SessionStateFilter
  onStateFilterChange: (value: SessionStateFilter) => void
  onRefresh: () => void
  isRefreshing: boolean
}

const fieldClass =
  'w-full rounded-lg border border-[var(--text)] bg-[var(--bg-main)] px-3 py-2.5 text-sm text-[var(--main-dark)] shadow-sm transition placeholder:text-[color-mix(in_srgb,var(--muted)_60%,transparent)] focus:border-[var(--accent)] focus:outline-none'

export function SessionTableMenu({
  search,
  onSearchChange,
  stateFilter,
  onStateFilterChange,
  onRefresh,
  isRefreshing,
}: SessionTableMenuProps) {
  return (
    <ThreeDotMenu label="Session table options" panelClassName="w-72">
      {(close) => (
        <>
          <label
            className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="session-search"
          >
            Search sessions
          </label>
          <div className="relative mt-1.5">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--muted)]"
              aria-hidden="true"
            />
            <input
              id="session-search"
              type="search"
              value={search}
              autoFocus
              placeholder="Device, MAC, IP, branch…"
              onChange={(event) => onSearchChange(event.target.value)}
              className={`${fieldClass} pl-9`}
            />
          </div>

          <label
            className="mt-4 block text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="session-state"
          >
            State
          </label>
          <select
            id="session-state"
            value={stateFilter}
            onChange={(event) =>
              onStateFilterChange(event.target.value as SessionStateFilter)
            }
            className={`${fieldClass} mt-1.5`}
          >
            <option value="all">All States</option>
            <option value="ACTIVE">Active Browsing</option>
            <option value="IDLE">Idle</option>
            <option value="CONNECTED">No Login</option>
            <option value="BYPASSED">Bypassed</option>
            <option value="BANNED">Banned</option>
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
