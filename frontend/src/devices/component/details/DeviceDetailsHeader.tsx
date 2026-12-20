/** Device details header: identity, transport, live status pills, 3-dot menu. */

import { RefreshCw } from 'lucide-react'

import {
  DEVICE_TABS,
  type DeviceTabId,
} from '@/devices/component/details/deviceTabs'
import type { Device, DeviceOverview } from '@/devices/service/deviceService'
import type { RadiusStatus } from '@/radius/service/radiusService'
import { RadiusStatusBadge } from '@/radius/component/RadiusStatusBadge'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { ThreeDotMenu } from '@/core/ui/threedotmenu'
import { styles } from '@/core/global_theme/styles'

export interface DeviceDetailsHeaderProps {
  device: Device
  overview: DeviceOverview | null
  radiusServerStatus: RadiusStatus
  activeTab: DeviceTabId
  isRefreshing: boolean
  overviewError: string | null
  onSelectTab: (id: DeviceTabId) => void
  onRefresh: () => void
}

const STATUS_TONES: Record<string, StatusTone> = {
  ACTIVE: 'active',
  INACTIVE: 'danger',
  UNREACHABLE: 'danger',
}

const VALUE = 'text-[14px] font-semibold text-[var(--main-dark)]'
const MUTED = 'text-[11px] text-[var(--muted)]'

function relativeTime(value: string | null): string {
  if (!value) return 'Never checked'
  const then = new Date(value).getTime()
  if (Number.isNaN(then)) return 'Never checked'
  const seconds = Math.max(0, Math.round((Date.now() - then) / 1000))
  if (seconds < 60) return 'Just now'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  return new Date(value).toLocaleDateString()
}

export function DeviceDetailsHeader({
  device,
  overview,
  radiusServerStatus,
  activeTab,
  isRefreshing,
  overviewError,
  onSelectTab,
  onRefresh,
}: DeviceDetailsHeaderProps) {
  const hotspots = overview?.hotspot_addresses ?? device.discovered_hotspot_addresses
  const users = overview?.active_sessions
  const capacity = overview?.capacity ?? device.capacity
  const level = overview?.license_level
  // Registry value, verbatim: device offline-ness lives in the Device pill.
  const radiusHealth = radiusServerStatus

  return (
    <header className="space-y-3">
      {/* Left: identity · Center: status pills · Right: 3-dot menu */}
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-4">
        <div className="min-w-0">
          <h1 className={`m-0 font-mono ${styles.text.h2}`}>{device.host_ip}</h1>
          <p className={`m-0 ${styles.text.h5}`}>
            {/* {device.public_id} · Port {device.api_port} ·{' '} */}
            {device.protocol === 'rest' ? 'REST_API' : 'BINARY_API'}
          </p>
        </div>

        <div className="order-3 flex w-full justify-center lg:order-2 lg:w-auto lg:flex-1">
          {/* One bar, hugging its content (image-2 style), not a full-width slab. */}
          <div className="flex w-fit max-w-full flex-wrap items-center justify-center gap-x-3 gap-y-1.5 rounded-xl bg-[var(--bg-soft)] px-3.5 py-4">
            <StatusBadge
              label={device.status}
              tone={STATUS_TONES[device.status] ?? 'unknown'}
            />
            <span className={VALUE}>Level {level ?? '—'}</span>
            <span
              className={`${VALUE} max-w-[240px] truncate`}
              title={hotspots.length > 0 ? hotspots.join(', ') : 'No hotspot server'}
            >
              {hotspots.length > 0 ? hotspots.join(', ') : '-'}
            </span>
            <span className={MUTED}>Last check: {relativeTime(device.last_check)}</span>
            <span className={VALUE}>
              Users:{' '}
              <span className="font-mono font-bold">{users ?? '—'}</span> /{' '}
              {capacity ?? '—'}
            </span>
            <span className="flex items-center gap-1.5">
              <span className={MUTED}>RADIUS</span>
              <RadiusStatusBadge status={radiusHealth} />
            </span>
          </div>
        </div>

        <div className="order-2 shrink-0 lg:order-3">
          <ThreeDotMenu label="Device sections" panelClassName="w-64">
            {(close) => (
              <div className="grid gap-1">
                {DEVICE_TABS.map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => {
                      close()
                      onSelectTab(tab.id)
                    }}
                    className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm font-medium transition ${
                      tab.id === activeTab
                        ? 'bg-[color-mix(in_srgb,var(--accent)_12%,white)] text-[var(--accent)]'
                        : 'text-[var(--main-dark)] hover:bg-[var(--bg-soft)]'
                    }`}
                  >
                    <tab.icon className="h-4 w-4" />
                    <span className="flex-1">{tab.label}</span>
                    {tab.available ? null : (
                      <span className="rounded-full bg-[var(--bg-soft)] px-1.5 py-0.5 text-[9px] font-semibold uppercase text-[var(--muted)]">
                        soon
                      </span>
                    )}
                  </button>
                ))}
                <div className="my-1 border-t border-[var(--text)]" />
                <button
                  type="button"
                  onClick={() => {
                    close()
                    onRefresh()
                  }}
                  className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm font-medium text-[var(--main-dark)] transition hover:bg-[var(--bg-soft)]"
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
        </div>
      </div>

      {overviewError ? (
        <p
          role="alert"
          className={`m-0 rounded-lg border border-[color-mix(in_srgb,var(--danger)_1%,transparent)] bg-[color-mix(in_srgb,var(--danger)_6%,white)] px-3 py-2 text-sm text-[var(--danger)]`}
        >
          Live router data unavailable: {overviewError}
        </p>
      ) : null}
    </header>
  )
}
