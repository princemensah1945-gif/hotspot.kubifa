/** Interfaces table: status, addresses and counters read from the router. */

import { ChevronLeft, ChevronRight, RefreshCw } from 'lucide-react'
import { useState } from 'react'

import type { DeviceInterfaces, NetworkInterface } from '@/devices/service/deviceService'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import { styles } from '@/core/global_theme/styles'
import { formatBytes } from '@/devices/utils/format'

//: The router returns every interface at once, so paging is client-side.
const PAGE_SIZE = 10

interface InterfacesTabProps {
  data: DeviceInterfaces | null
  isLoading: boolean
  error: string | null
  onRefresh: () => void
}

function state(entry: NetworkInterface): { label: string; tone: StatusTone } {
  if (entry.disabled) return { label: 'DISABLED', tone: 'inactive' }
  if (entry.running) return { label: 'RUNNING', tone: 'active' }
  return { label: 'DOWN', tone: 'pending' }
}

const columns: TableColumn<NetworkInterface>[] = [
  {
    key: 'interface',
    header: 'Interface',
    render: (entry) => (
      <span className={styles.table.cellActive}>{entry.name}</span>
    ),
  },
  {
    key: 'type',
    header: 'Type',
    render: (entry) => <span className={styles.table.cellMuted}>{entry.type}</span>,
  },
  {
    key: 'status',
    header: 'Status',
    render: (entry) => {
      const { label, tone } = state(entry)
      return <StatusBadge label={label} tone={tone} />
    },
  },
  {
    key: 'speed',
    header: 'Link speed',
    render: (entry) => (
      <span className={`${styles.table.cellMuted} font-mono`}>{entry.speed ?? '—'}</span>
    ),
  },
  {
    key: 'mac',
    header: 'MAC address',
    render: (entry) => (
      <span className={`${styles.table.cellMuted} font-mono`}>
        {entry.mac_address ?? '—'}
      </span>
    ),
  },
  {
    key: 'address',
    header: 'IP address',
    render: (entry) =>
      entry.addresses.length === 0 ? (
        <span className={styles.table.cellMuted}>—</span>
      ) : (
        <span className={`${styles.table.cellMuted} font-mono`}>
          {entry.addresses.join(', ')}
        </span>
      ),
  },
  {
    key: 'throughput',
    header: 'Throughput',
    render: (entry) => (
      <span className="grid gap-0.5 font-mono text-xs">
        <span className="text-[var(--accent)]">↓ {formatBytes(entry.rx_bytes)}</span>
        <span className="text-[var(--pending)]">↑ {formatBytes(entry.tx_bytes)}</span>
      </span>
    ),
  },
  {
    key: 'enabled',
    header: 'Enabled',
    render: (entry) => (
      <StatusBadge
        label={entry.disabled ? 'Off' : 'On'}
        tone={entry.disabled ? 'inactive' : 'active'}
      />
    ),
  },
]

export function InterfacesTab({
  data,
  isLoading,
  error,
  onRefresh,
}: InterfacesTabProps) {
  const interfaces = data?.interfaces ?? []
  const [page, setPage] = useState(1)

  const total = interfaces.length
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  // A refresh can shrink the list under the current page - clamp instead of
  // rendering an empty page.
  const currentPage = Math.min(page, totalPages)
  const start = total === 0 ? 0 : (currentPage - 1) * PAGE_SIZE + 1
  const end = Math.min(currentPage * PAGE_SIZE, total)
  const visible = interfaces.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE)

  return (
    <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
      <Table
        columns={columns}
        rows={visible}
        getRowKey={(entry) => entry.name}
        isLoading={isLoading}
        loadingRows={6}
        rowClassName="transition hover:bg-[var(--bg-soft)]"
        tableClassName="min-w-[980px]"
        title={`Interfaces · ${data?.total ?? 0}`}
        actions={
          <button
            type="button"
            onClick={onRefresh}
            disabled={isLoading}
            className="inline-flex items-center gap-2 rounded-lg border border-[var(--text)] px-3 py-2 text-sm font-semibold text-[var(--main-dark)] transition hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw
              className={`h-4 w-4 ${isLoading ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            Refresh
          </button>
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
        emptyState={
          <p className="m-0 text-center text-sm text-[var(--muted)]">
            No interfaces were returned by the router.
          </p>
        }
      />
      <div className="flex flex-col items-center gap-3 border-t border-[var(--text)] px-5 py-4 text-[var(--muted)] sm:flex-row sm:items-center sm:justify-between">
        <p className={`m-0 ${styles.table.Showing}`}>
          Showing {start} to {end} of {total} entries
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

      <p className="m-0 border-t border-[var(--text)] px-5 py-3 text-xs text-[var(--muted)]">
        Throughput shows the interface counters reported by RouterOS. Enabling or
        disabling an interface is not wired yet.
      </p>
    </section>
  )
}
