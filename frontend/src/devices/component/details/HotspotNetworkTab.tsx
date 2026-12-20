/**
 * Hotspot & Network: servers, IP pools, DHCP leases and the walled garden.
 *
 * One request fills all four tables (the router is queried in a single adapter
 * session); each table is the shared `core/ui/table` with its own pager.
 */

import { ChevronLeft, ChevronRight, Loader2, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import type {
  DhcpLease,
  HotspotNetwork,
  HotspotServer,
  IpPool,
  WalledGardenEntry,
} from '@/devices/service/deviceService'
import {
  deviceErrorMessage,
  deviceService,
} from '@/devices/service/deviceService'
import { StatusBadge } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import { styles } from '@/core/global_theme/styles'

const PAGE_SIZE = 10

interface HotspotNetworkTabProps {
  deviceId: number
}

const DASH = '—'

const SERVER_COLUMNS: TableColumn<HotspotServer>[] = [
  {
    key: 'name',
    header: 'Server',
    render: (row) => <span className={styles.table.cellActive}>{row.name}</span>,
  },
  {
    key: 'interface',
    header: 'Interface',
    render: (row) => (
      <span className={`${styles.table.cellMuted} font-mono`}>
        {row.interface ?? DASH}
      </span>
    ),
  },
  {
    key: 'profile',
    header: 'Profile',
    render: (row) => <span className={styles.table.cellMuted}>{row.profile ?? DASH}</span>,
  },
  {
    key: 'pool',
    header: 'Address pool',
    render: (row) => (
      <span className={`${styles.table.cellMuted} font-mono`}>
        {row.address_pool ?? DASH}
      </span>
    ),
  },
  {
    key: 'idle',
    header: 'Idle timeout',
    render: (row) => (
      <span className={`${styles.table.cellMuted} font-mono`}>
        {row.idle_timeout ?? DASH}
      </span>
    ),
  },
  {
    key: 'status',
    header: 'Status',
    render: (row) => (
      <StatusBadge
        label={row.status}
        tone={row.status === 'ACTIVE' ? 'active' : 'inactive'}
      />
    ),
  },
]

const POOL_COLUMNS: TableColumn<IpPool>[] = [
  {
    key: 'name',
    header: 'Pool name',
    render: (row) => <span className={styles.table.cellActive}>{row.name}</span>,
  },
  {
    key: 'ranges',
    header: 'Range(s)',
    render: (row) => (
      <span className={`${styles.table.cellMuted} font-mono`}>{row.ranges ?? DASH}</span>
    ),
  },
  {
    key: 'comment',
    header: 'Comment',
    render: (row) => <span className={styles.table.cellMuted}>{row.comment ?? DASH}</span>,
  },
]

const LEASE_COLUMNS: TableColumn<DhcpLease>[] = [
  {
    key: 'address',
    header: 'Address',
    render: (row) => (
      <span className={`${styles.table.cellActive} font-mono`}>{row.address ?? DASH}</span>
    ),
  },
  {
    key: 'mac',
    header: 'MAC address',
    render: (row) => (
      <span className={`${styles.table.cellMuted} font-mono`}>
        {row.mac_address ?? DASH}
      </span>
    ),
  },
  {
    key: 'host',
    header: 'Host name',
    render: (row) => <span className={styles.table.cellMuted}>{row.host_name ?? DASH}</span>,
  },
  {
    key: 'server',
    header: 'Server',
    render: (row) => <span className={styles.table.cellMuted}>{row.server ?? DASH}</span>,
  },
  {
    key: 'status',
    header: 'Status',
    render: (row) => (
      <span className={styles.table.cellMuted}>{row.status ?? DASH}</span>
    ),
  },
  {
    key: 'lastSeen',
    header: 'Last seen',
    render: (row) => (
      <span className={styles.table.cellMuted}>{row.last_seen ?? DASH}</span>
    ),
  },
]

const WALLED_GARDEN_COLUMNS: TableColumn<WalledGardenEntry>[] = [
  {
    key: 'action',
    header: 'Action',
    render: (row) => (
      <StatusBadge
        label={row.action}
        tone={row.action === 'ALLOW' ? 'active' : 'danger'}
      />
    ),
  },
  {
    key: 'server',
    header: 'Server',
    render: (row) => <span className={styles.table.cellMuted}>{row.server ?? DASH}</span>,
  },
  {
    key: 'destination',
    header: 'Destination',
    render: (row) => (
      <span className={`${styles.table.cellMuted} font-mono`}>
        {row.destination ?? DASH}
      </span>
    ),
  },
  {
    key: 'port',
    header: 'Port',
    render: (row) => (
      <span className={`${styles.table.cellMuted} font-mono`}>{row.port ?? DASH}</span>
    ),
  },
  {
    key: 'comment',
    header: 'Comment',
    render: (row) => <span className={styles.table.cellMuted}>{row.comment ?? DASH}</span>,
  },
]

interface SectionTableProps<T> {
  title: string
  columns: TableColumn<T>[]
  rows: T[]
  getRowKey: (row: T) => string
  emptyMessage: string
  isLoading: boolean
}

/** Shared table + pager, so all four sections behave identically. */
function SectionTable<T>({
  title,
  columns,
  rows,
  getRowKey,
  emptyMessage,
  isLoading,
}: SectionTableProps<T>) {
  const [page, setPage] = useState(1)

  const total = rows.length
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)
  const start = total === 0 ? 0 : (currentPage - 1) * PAGE_SIZE + 1
  const end = Math.min(currentPage * PAGE_SIZE, total)
  const visible = rows.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE)

  return (
    <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
      <Table
        columns={columns}
        rows={visible}
        getRowKey={getRowKey}
        isLoading={isLoading}
        loadingRows={3}
        rowClassName="transition hover:bg-[var(--bg-soft)]"
        title={`${title} · ${total}`}
        emptyState={
          <p className="m-0 text-center text-sm text-[var(--muted)]">{emptyMessage}</p>
        }
      />

      <div className="flex flex-col items-center gap-3 border-t border-[var(--text)] px-5 py-4 text-[var(--muted)] sm:flex-row sm:items-center sm:justify-between">
        <p className={`m-0 ${styles.table.Showing}`}>
          Showing {start} to {end} of {total} entries
        </p>

        {totalPages > 1 ? (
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
        ) : null}
      </div>
    </section>
  )
}

export function HotspotNetworkTab({ deviceId }: HotspotNetworkTabProps) {
  const [data, setData] = useState<HotspotNetwork | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    deviceService
      .hotspotNetwork(deviceId, controller.signal)
      .then((response) => {
        if (active) setData(response)
      })
      .catch((caught: unknown) => {
        if (!active) return
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        setError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [deviceId, reloadKey])

  const refresh = useCallback(() => setReloadKey((key) => key + 1), [])

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className={`m-0 ${styles.text.hint}`}>
          Hotspot configuration read live from the router.
        </p>
        <button
          type="button"
          onClick={refresh}
          disabled={isLoading}
          className="inline-flex items-center gap-2 rounded-lg border border-[var(--text)] px-3 py-2 text-sm font-semibold text-[var(--main-dark)] transition hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isLoading ? (
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          ) : (
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
          )}
          Refresh
        </button>
      </div>

      {error ? (
        <p role="alert" className={styles.form.notice}>
          {error}
        </p>
      ) : null}

      <SectionTable
        title="Hotspot Servers"
        columns={SERVER_COLUMNS}
        rows={data?.servers ?? []}
        getRowKey={(row) => row.name}
        emptyMessage="No hotspot server is configured on this router."
        isLoading={isLoading}
      />

      <SectionTable
        title="DHCP / IP Pools"
        columns={POOL_COLUMNS}
        rows={data?.pools ?? []}
        getRowKey={(row) => row.name}
        emptyMessage="No IP pools."
        isLoading={isLoading}
      />

      <SectionTable
        title="DHCP Leases"
        columns={LEASE_COLUMNS}
        rows={data?.leases ?? []}
        getRowKey={(row) => `${row.address ?? row.mac_address ?? 'lease'}`}
        emptyMessage="No DHCP leases."
        isLoading={isLoading}
      />

      <SectionTable
        title="Walled Garden"
        columns={WALLED_GARDEN_COLUMNS}
        rows={data?.walled_garden ?? []}
        getRowKey={(row) =>
          `${row.action}-${row.server ?? 'all'}-${row.destination ?? 'any'}-${row.port ?? 'any'}-${row.comment ?? ''}`
        }
        emptyMessage="The walled garden is empty."
        isLoading={isLoading}
      />
    </div>
  )
}
