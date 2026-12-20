/**
 * VPN page - WireGuard tunnels between the hub and every branch router.
 *
 * Mirrors the Branch page: title/subtitle, four stat cards, then a registry
 * card whose header carries the actions and whose footer carries pagination.
 */

import { ChevronLeft, ChevronRight, Trash2, Wrench } from 'lucide-react'
import { useState } from 'react'

import { styles } from '@/core/global_theme/styles'
import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { StatCard } from '@/core/ui/stats'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import { ProvisionVpnModal } from '@/vpn/component/ProvisionVpnModal'
import { TunnelSetupModal } from '@/vpn/component/TunnelSetupModal'
import { VpnTableMenu } from '@/vpn/component/VpnTableMenu'
import { useVpnPeers } from '@/vpn/hook/useVpnPeers'
import {
  relativeHandshake,
  truncateKey,
  vpnErrorMessage,
  vpnService,
  type VpnPeer,
  type VpnStatus,
} from '@/vpn/service/vpnService'

const PAGE_SIZE = 10

const VPN_TONES: Record<VpnStatus, StatusTone> = {
  CONNECTED: 'active',
  DISCONNECTED: 'danger',
  UNKNOWN: 'unknown',
  // Hub client created, no device bound yet (VPN-first onboarding).
  PENDING: 'pending',
}

function shortName(value: string): string {
  const name = (value || '').trim()
  return name.length <= 22 ? name : `${name.slice(0, 12)}…${name.slice(-6)}`
}

export function VpnPage() {
  const { peers, isLoading, error, refresh } = useVpnPeers()
  const [isProvisioning, setIsProvisioning] = useState(false)
  const [isSettingUp, setIsSettingUp] = useState(false)
  const [setupPeer, setSetupPeer] = useState<VpnPeer | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [page, setPage] = useState(1)

  const connected = peers.filter((peer) => peer.status === 'CONNECTED').length
  const disconnected = peers.filter((peer) => peer.status === 'DISCONNECTED').length
  const pending = peers.filter((peer) => peer.device_id === null).length

  const totalPages = Math.max(1, Math.ceil(peers.length / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)
  const startIndex = (currentPage - 1) * PAGE_SIZE
  const visiblePeers = peers.slice(startIndex, startIndex + PAGE_SIZE)
  const start = peers.length === 0 ? 0 : startIndex + 1
  const end = Math.min(currentPage * PAGE_SIZE, peers.length)

  async function removePeer(peer: VpnPeer) {
    const confirmed = window.confirm(
      `Remove the tunnel for ${peer.router_name} (${peer.vpn_ip})? ` +
        'The hub client and the router interface are both deleted.',
    )
    if (!confirmed) return

    setBusyId(peer.id)
    setActionError(null)
    try {
      await vpnService.remove(peer.id)
      refresh()
    } catch (cause) {
      setActionError(vpnErrorMessage(cause))
    } finally {
      setBusyId(null)
    }
  }

  const columns: TableColumn<VpnPeer>[] = [
    {
      key: 'router',
      header: 'Router Name',
      render: (peer) => (
        <div className="grid gap-0.5">
          <span className={styles.table.cellActive} title={peer.router_name}>
            {shortName(peer.router_name)}
          </span>
          <span className={`font-mono ${styles.table.cellMuted}`}>
            {peer.device_id === null ? 'device: not bound' : `device #${peer.device_id}`}
          </span>
        </div>
      ),
    },
    {
      key: 'vpn_ip',
      header: 'VPN IP',
      render: (peer) => (
        <span className={`font-mono ${styles.table.cellMuted}`}>{peer.vpn_ip}</span>
      ),
    },
    {
      key: 'public_key',
      header: 'Public Key',
      render: (peer) => (
        <span className={`font-mono ${styles.table.cellMuted}`} title={peer.public_key}>
          {truncateKey(peer.public_key)}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (peer) => (
        <StatusBadge label={peer.status} tone={VPN_TONES[peer.status] ?? 'unknown'} />
      ),
    },
    {
      key: 'handshake',
      header: 'Last Handshake',
      render: (peer) => (
        <span
          className={styles.table.cellMuted}
          title={
            peer.last_handshake
              ? new Date(peer.last_handshake).toLocaleString()
              : 'No handshake recorded'
          }
        >
          {relativeHandshake(peer.last_handshake)}
        </span>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (peer) => (
        <TableActions>
          <ActionIconButton
            icon={Wrench}
            label={`Set up ${peer.router_name}`}
            disabled={busyId === peer.id}
            onClick={() => {
              setSetupPeer(peer)
              setIsSettingUp(true)
            }}
          />
          <ActionIconButton
            icon={Trash2}
            tone="delete"
            label={`Remove ${peer.router_name}`}
            disabled={busyId === peer.id}
            onClick={() => void removePeer(peer)}
          />
        </TableActions>
      ),
    },
  ]

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>VPN</h1>
        <p className={`m-0 ${styles.text.h5}`}>
          WireGuard tunnels · {peers.length} peer{peers.length === 1 ? '' : 's'}
        </p>
      </header>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Total Tunnels" value={peers.length} hint="Provisioned" />
        <StatCard label="Connected" value={connected} hint="Fresh handshake" />
        <StatCard label="Disconnected" value={disconnected} hint="No recent handshake" />
        <StatCard label="Pending" value={pending} hint="No device bound yet" />
      </div>

      <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
        <Table
          columns={columns}
          rows={visiblePeers}
          getRowKey={(peer) => peer.id}
          isLoading={isLoading}
          title="WireGuard Peers"
          actions={
            <VpnTableMenu
              onNewTunnel={() => {
                setSetupPeer(null)
                setIsSettingUp(true)
              }}
              onProvision={() => setIsProvisioning(true)}
              onRefresh={refresh}
              isRefreshing={isLoading}
            />
          }
          notice={
            <>
              {error ? (
                <p
                  role="alert"
                  className="m-0 border-b border-[color-mix(in_srgb,var(--danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,white)] px-5 py-3 text-sm text-[var(--danger)]"
                >
                  {error}
                </p>
              ) : null}
              {actionError ? (
                <p
                  role="alert"
                  className="m-0 border-b border-[color-mix(in_srgb,var(--danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,white)] px-5 py-3 text-sm text-[var(--danger)]"
                >
                  {actionError}
                </p>
              ) : null}
            </>
          }
          emptyState={
            <p className={`m-0 text-center ${styles.table.cellMuted}`}>
              No tunnels yet. Provision one to bring a branch router onto the
              WireGuard hub.
            </p>
          }
        />

        <div className="flex flex-col items-center gap-3 border-t border-[var(--text)] px-5 py-4 text-[var(--muted)] sm:flex-row sm:items-center sm:justify-between">
          <p className={`m-0 ${styles.table.Showing}`}>
            Showing {start} to {end} of {peers.length} entries
          </p>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPage(currentPage - 1)}
              disabled={currentPage <= 1 || isLoading}
              aria-label="Previous page"
              className={styles.table.nextforPrev}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </button>
            <span className={styles.table.Showing}>
              Page {currentPage} of {totalPages}
            </span>
            <button
              type="button"
              onClick={() => setPage(currentPage + 1)}
              disabled={currentPage >= totalPages || isLoading}
              aria-label="Next page"
              className={styles.table.nextforPrev}
            >
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </section>

      {isProvisioning ? (
        <ProvisionVpnModal
          onClose={() => setIsProvisioning(false)}
          onProvisioned={() => refresh()}
        />
      ) : null}

      {isSettingUp ? (
        <TunnelSetupModal
          peer={setupPeer}
          onClose={() => {
            setIsSettingUp(false)
            setSetupPeer(null)
          }}
          onChanged={refresh}
        />
      ) : null}
    </div>
  )
}
