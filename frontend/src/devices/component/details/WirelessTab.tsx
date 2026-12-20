/**
 * Wireless: interfaces read from the router with an enable/disable switch.
 *
 * The toggle is a RouterOS write (`/interface/set disabled=...`), so the list is
 * re-read after it succeeds instead of being patched locally.
 */

import { ChevronLeft, ChevronRight, Power, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import type { WirelessInterface } from '@/devices/service/deviceService'
import {
  deviceErrorMessage,
  deviceService,
} from '@/devices/service/deviceService'
import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { StatusBadge } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import { styles } from '@/core/global_theme/styles'

const PAGE_SIZE = 10
const DASH = '—'

interface WirelessTabProps {
  deviceId: number
}

export function WirelessTab({ deviceId }: WirelessTabProps) {
  const [interfaces, setInterfaces] = useState<WirelessInterface[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    deviceService
      .wireless(deviceId, controller.signal)
      .then((response) => {
        if (active) setInterfaces(response.interfaces)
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

  const toggle = async (entry: WirelessInterface) => {
    if (!entry.id) return
    setBusyId(entry.id)
    setError(null)
    try {
      await deviceService.setWirelessEnabled(deviceId, entry.id, entry.disabled)
      refresh()
    } catch (caught: unknown) {
      setError(deviceErrorMessage(caught))
    } finally {
      setBusyId(null)
    }
  }

  const total = interfaces.length
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)
  const start = total === 0 ? 0 : (currentPage - 1) * PAGE_SIZE + 1
  const end = Math.min(currentPage * PAGE_SIZE, total)
  const visible = interfaces.slice(
    (currentPage - 1) * PAGE_SIZE,
    currentPage * PAGE_SIZE,
  )

  const columns: TableColumn<WirelessInterface>[] = [
    {
      key: 'interface',
      header: 'Interface',
      render: (entry) => (
        <>
          <p className={`m-0 font-mono ${styles.table.cellActive}`}>{entry.name}</p>
          <p className={`m-0 ${styles.table.cellMuted}`}>WIRELESS</p>
          <p className={`m-0 font-mono ${styles.table.cellMuted}`}>
            {entry.mac_address ?? DASH}
          </p>
        </>
      ),
    },
    {
      key: 'ssid',
      header: 'SSID',
      render: (entry) => (
        <span className={styles.table.cellActive}>{entry.ssid ?? DASH}</span>
      ),
    },
    {
      key: 'band',
      header: 'Band',
      render: (entry) => (
        <span className={`${styles.table.cellMuted} font-mono`}>{entry.band ?? DASH}</span>
      ),
    },
    {
      key: 'frequency',
      header: 'Frequency',
      render: (entry) => (
        <span className={`${styles.table.cellMuted} font-mono`}>
          {entry.frequency ?? DASH}
        </span>
      ),
    },
    {
      key: 'width',
      header: 'Channel width',
      render: (entry) => (
        <span className={`${styles.table.cellMuted} font-mono`}>
          {entry.channel_width ?? DASH}
        </span>
      ),
    },
    {
      key: 'security',
      header: 'Security profile',
      render: (entry) => (
        <span className={styles.table.cellMuted}>{entry.security_profile ?? DASH}</span>
      ),
    },
    {
      key: 'txPower',
      header: 'Tx power',
      render: (entry) => (
        <span className={`${styles.table.cellMuted} font-mono`}>
          {entry.tx_power ?? DASH}
        </span>
      ),
    },
    {
      key: 'mode',
      header: 'Mode',
      render: (entry) => (
        <span className={`${styles.table.cellMuted} font-mono`}>{entry.mode ?? DASH}</span>
      ),
    },
    {
      key: 'country',
      header: 'Country',
      render: (entry) => (
        <span className={`${styles.table.cellMuted} font-mono`}>
          {entry.country ?? DASH}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (entry) => (
        <StatusBadge
          label={entry.status}
          tone={entry.status === 'ACTIVE' ? 'active' : 'inactive'}
        />
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (entry) => (
        <TableActions>
          <ActionIconButton
            icon={Power}
            tone={entry.disabled ? 'enable' : 'disable'}
            label={
              entry.disabled
                ? `Enable ${entry.name}`
                : `Disable ${entry.name}`
            }
            title={entry.disabled ? 'Enable interface' : 'Disable interface'}
            disabled={!entry.id || busyId === entry.id}
            onClick={() => void toggle(entry)}
          />
        </TableActions>
      ),
    },
  ]

  return (
    <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
      <Table
        columns={columns}
        rows={visible}
        getRowKey={(entry) => entry.id ?? entry.name}
        isLoading={isLoading}
        loadingRows={3}
        rowClassName="transition hover:bg-[var(--bg-soft)]"
        tableClassName="min-w-[1200px]"
        title={`Wireless Interfaces · ${total}`}
        actions={
          <button
            type="button"
            onClick={refresh}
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
            This router has no wireless interfaces (no `/interface/wifi` entries).
          </p>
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
