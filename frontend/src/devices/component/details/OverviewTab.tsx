/** Overview grid: live router metrics straight from `/system/resource`. */

import type { ReactNode } from 'react'

import type { Device, DeviceOverview } from '@/devices/service/deviceService'
import type { RadiusStatus } from '@/radius/service/radiusService'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { styles } from '@/core/global_theme/styles'
import {
  formatMegabytes,
  formatUptime,
  percent,
} from '@/devices/utils/format'

interface OverviewTabProps {
  device: Device
  overview: DeviceOverview | null
  isLoading: boolean
  radiusServerStatus: RadiusStatus
}

const RADIUS_TONES: Record<RadiusStatus, StatusTone> = {
  ACTIVE: 'active',
  UNREACHABLE: 'danger',
  UNKNOWN: 'unknown',
}

interface MetricCardProps {
  label: string
  value: ReactNode
  hint: ReactNode
  bar?: { percent: number; tone: 'accent' | 'info' } | null
}

const BAR_TONE = {
  accent: 'bg-[var(--accent)]',
  info: 'bg-[color-mix(in_srgb,var(--accent)_55%,#3b82f6)]',
}

function MetricCard({ label, value, hint, bar = null }: MetricCardProps) {
  return (
    <article className="p-4">
      <p className={`${styles.text.label}`}>
        {label}
      </p>
      <p className={`${styles.text.h4} !text-[var(--main-dark)] !font-display !font-bold py-2`}>{value}</p>
      {bar ? (
        <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-soft)]">
          <div
            className={`h-full rounded-full ${BAR_TONE[bar.tone]}`}
            style={{ width: `${bar.percent}%` }}
          />
        </div>
      ) : null}
      <p className={`${styles.text.hint}`}>{hint}</p>
    </article>
  )
}

function Skeleton() {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {Array.from({ length: 6 }, (_, index) => (
        <div
          key={`overview-skeleton-${index}`}
          className="h-[104px] animate-pulse rounded-xl bg-[var(--bg-soft)]"
        />
      ))}
    </div>
  )
}

export function OverviewTab({
  device,
  overview,
  isLoading,
  radiusServerStatus,
}: OverviewTabProps) {
  if (isLoading && !overview) return <Skeleton />

  const radiusHealth: RadiusStatus = radiusServerStatus

  const cpu = overview?.cpu_load ?? null
  const totalMemory = overview?.total_memory ?? null
  const usedMemory =
    overview && overview.total_memory !== null && overview.free_memory !== null
      ? overview.total_memory - overview.free_memory
      : null
  const memoryPercent = percent(usedMemory, totalMemory)
  const hotspotCount = overview?.hotspot_addresses.length ?? 0
  const live = overview !== null

  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      <MetricCard
        label="CPU load"
        value={cpu === null ? '—' : `${cpu}%`}
        hint={
          overview
            ? `${overview.cpu_count ?? '—'} core(s) · ${overview.cpu_frequency ?? '—'} MHz`
            : 'Waiting for the router'
        }
        bar={cpu === null ? null : { percent: cpu, tone: 'accent' }}
      />
      <MetricCard
        label="Memory usage"
        value={
          usedMemory === null || totalMemory === null
            ? '—'
            : `${formatMegabytes(usedMemory)} / ${formatMegabytes(totalMemory)}`
        }
        hint={memoryPercent === null ? 'No data' : `${memoryPercent}% used`}
        bar={
          memoryPercent === null ? null : { percent: memoryPercent, tone: 'info' }
        }
      />
      <MetricCard
        label="Uptime"
        value={formatUptime(overview?.uptime ?? null)}
        hint={overview?.uptime ?? '—'}
      />
      <MetricCard
        label="Firmware"
        value={overview?.os_version ?? device.os_version ?? '—'}
        hint={overview?.architecture ?? 'RouterOS'}
      />
      <MetricCard
        label="Board name"
        value={overview?.board_name ?? '—'}
        hint={overview?.identity ?? 'System identity'}
      />
      <MetricCard
        label="Licence level"
        value={`Level ${overview?.license_level ?? '—'}`}
        hint="Auto-detected from RouterOS"
      />
      <MetricCard
        label="System date & time"
        value={overview?.clock_time ?? '—'}
        hint={
          [overview?.clock_date, overview?.time_zone].filter(Boolean).join(' · ') || '—'
        }
      />
      <MetricCard
        label="Connection"
        value={
          <StatusBadge label="Connected" tone={live ? 'active' : 'inactive'} />
        }
        hint={live ? `Fetched ${new Date(overview.fetched_at).toLocaleTimeString()}` : 'API probe'}
      />
      <MetricCard
        label="Authentication"
        value={
          <StatusBadge
            label="Authenticated"
            tone={live ? 'active' : 'inactive'}
          />
        }
        hint={device.username}
      />
      <MetricCard
        label="API read"
        value={
          <StatusBadge label="OK" tone={overview?.os_version ? 'active' : 'inactive'} />
        }
        hint="System resource read back"
      />
      <MetricCard
        label="Hotspots"
        value={hotspotCount}
        hint={
          hotspotCount === 0
            ? 'No hotspot server configured'
            : (overview?.hotspot_addresses.join(', ') ?? '')
        }
      />
      <MetricCard
        label="Users"
        value={`${overview?.active_sessions ?? 0} / ${overview?.capacity ?? device.capacity ?? '—'}`}
        hint="Active hotspot sessions"
      />
      <MetricCard
        label="Last check"
        value={
          device.last_check
            ? new Date(device.last_check).toLocaleString()
            : 'Never checked'
        }
        hint="API health probe"
      />
      <MetricCard
        label="RADIUS"
        value={<StatusBadge label={radiusHealth} tone={RADIUS_TONES[radiusHealth]} />}
        hint={`NAS ${device.nas_address}`}
      />
      {/* <MetricCard
        label="Reason"
        value={device.status === 'ACTIVE' ? '—' : 'Check failed'}
        hint={device.status === 'ACTIVE' ? 'All checks passed' : 'Run a probe to see why'}
      /> */}
      <MetricCard
        label="Protocol"
        value={device.protocol === 'rest' ? 'REST_API' : 'BINARY_API'}
        hint={`Port ${device.api_port}`}
      />
      <MetricCard
        label="Branch"
        value={device.branch_name ?? `Branch #${device.branch_id}`}
        hint={`Device #${device.id}`}
      />

      <p className={`m-0 col-span-full ${styles.text.hint}`}>
        Values are read live from the router; the status pills come from the last
        health probe.
      </p>
    </div>
  )
}
