import { Plus, RefreshCw } from 'lucide-react'

import { ThreeDotMenu } from '@/core/ui/threedotmenu'

interface PlanTableMenuProps {
  onAdd: () => void
  onRefresh: () => void
  isRefreshing: boolean
}

export function PlanTableMenu({
  onAdd,
  onRefresh,
  isRefreshing,
}: PlanTableMenuProps) {
  return (
    <ThreeDotMenu label="Plan table options" panelClassName="w-64">
      {(close) => (
        <div className="grid gap-2">
          <button
            type="button"
            onClick={() => {
              close()
              onAdd()
            }}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--accent)] px-3 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Create Plan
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
      )}
    </ThreeDotMenu>
  )
}
