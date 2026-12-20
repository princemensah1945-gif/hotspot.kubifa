import { Plus, RefreshCw, Search } from 'lucide-react'

import type { DeviceStatusFilter } from '@/devices/hook/useDevices'
import { ThreeDotMenu } from '@/core/ui/threedotmenu'

interface DeviceTableMenuProps {
  search: string
  onSearchChange: (value: string) => void
  statusFilter: DeviceStatusFilter
  onStatusFilterChange: (value: DeviceStatusFilter) => void
  onAdd: () => void
  onRefresh: () => void
  isRefreshing: boolean
}

const fieldClass =
  'w-full rounded-lg border border-[var(--text)] bg-[var(--bg-main)] px-3 py-2.5 text-sm text-[var(--main-dark)] shadow-sm transition placeholder:text-[color-mix(in_srgb,var(--muted)_60%,transparent)] focus:border-[var(--accent)] focus:outline-none'

export function DeviceTableMenu({
  search,
  onSearchChange,
  statusFilter,
  onStatusFilterChange,
  onAdd,
  onRefresh,
  isRefreshing,
}: DeviceTableMenuProps) {
  return (
    <ThreeDotMenu label="Device table options" panelClassName="w-72">
      {(close) => (
        <>
          <label
            className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="device-search"
          >
            Search devices
          </label>
          <div className="relative mt-1.5">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--muted)]"
              aria-hidden="true"
            />
            <input
              id="device-search"
              type="search"
              value={search}
              autoFocus
              placeholder="Search by IP, user or OS…"
              onChange={(event) => onSearchChange(event.target.value)}
              className={`${fieldClass} pl-9`}
            />
          </div>

          <label
            className="mt-4 block text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--muted)]"
            htmlFor="device-status"
          >
            Status
          </label>
          <select
            id="device-status"
            value={statusFilter}
            onChange={(event) =>
              onStatusFilterChange(event.target.value as DeviceStatusFilter)
            }
            className={`${fieldClass} mt-1.5`}
          >
            <option value="all">All Devices</option>
            <option value="active">Active only</option>
            <option value="unreachable">Unreachable only</option>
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
              Add Device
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
