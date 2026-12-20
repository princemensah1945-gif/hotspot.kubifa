/**
 * VPN table menu - mirrors `BranchTableMenu`.
 *
 * The three-dot panel owns the table actions: create a tunnel (VPN-first, the
 * production path), provision one against a router that is already reachable
 * (lab / public IP), or refresh the peer list (which also polls itself).
 */

import { Link2, Plus, RefreshCw } from 'lucide-react'

import { ThreeDotMenu } from '@/core/ui/threedotmenu'

interface VpnTableMenuProps {
  /** VPN-first: hub allocates the tunnel, the script is applied on site. */
  onNewTunnel: () => void
  /** Device-first: the router answers now, so it is configured over REST. */
  onProvision: () => void
  onRefresh: () => void
  isRefreshing: boolean
}

export function VpnTableMenu({
  onNewTunnel,
  onProvision,
  onRefresh,
  isRefreshing,
}: VpnTableMenuProps) {
  return (
    <ThreeDotMenu label="VPN table options" panelClassName="w-64">
      {(close) => (
        <div className="grid gap-2">
          <button
            type="button"
            onClick={() => {
              close()
              onNewTunnel()
            }}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--accent)] px-3 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            New tunnel (VPN first)
          </button>
          <button
            type="button"
            onClick={() => {
              close()
              onProvision()
            }}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--text)] px-3 py-2.5 text-sm font-semibold text-[var(--main-dark)] transition hover:border-[var(--accent)] hover:text-[var(--accent)]"
          >
            <Link2 className="h-4 w-4" aria-hidden="true" />
            Provision now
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
