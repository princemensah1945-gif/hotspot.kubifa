import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'

import { BackupsTab } from '@/devices/component/details/BackupsTab'
import { DeviceDetailsHeader } from '@/devices/component/details/DeviceDetailsHeader'
import type { DeviceTabId } from '@/devices/component/details/deviceTabs'
import { FlashFilesTab } from '@/devices/component/details/FlashFilesTab'
import { HotspotNetworkTab } from '@/devices/component/details/HotspotNetworkTab'
import { InterfacesTab } from '@/devices/component/details/InterfacesTab'
import { LogsTab } from '@/devices/component/details/LogsTab'
import { OverviewTab } from '@/devices/component/details/OverviewTab'
import { TopologyTab } from '@/devices/component/details/TopologyTab'
import { WalledGardenTab } from '@/devices/component/details/WalledGardenTab'
import { WirelessTab } from '@/devices/component/details/WirelessTab'
import { useDeviceDetails } from '@/devices/hook/useDeviceDetails'
import { useRadiusServerStatus } from '@/radius/hook/useRadiusServerStatus'
import {
  deviceErrorMessage,
  deviceService,
  type DeviceInterfaces,
} from '@/devices/service/deviceService'
import { styles } from '@/core/global_theme/styles'

export function DeviceDetailsPage() {
  const { publicId } = useParams<{ publicId: string }>()

  const { device, overview, isLoading, isRefreshing, error, overviewError, refresh } =
    useDeviceDetails(publicId ?? null)
  const deviceId = device?.id ?? null

  // RADIUS Registry health, mirrored into the device status pills.
  const radiusServerStatus = useRadiusServerStatus()

  const [tab, setTab] = useState<DeviceTabId>('overview')

  const [interfaces, setInterfaces] = useState<DeviceInterfaces | null>(null)
  const [isLoadingInterfaces, setIsLoadingInterfaces] = useState(false)
  const [interfacesError, setInterfacesError] = useState<string | null>(null)
  const [interfacesKey, setInterfacesKey] = useState(0)

  // Interfaces are only fetched when the tab is opened (and on refresh).
  useEffect(() => {
    if (tab !== 'interfaces' || deviceId === null) return

    const controller = new AbortController()
    let active = true

    setIsLoadingInterfaces(true)
    setInterfacesError(null)

    deviceService
      .interfaces(deviceId, controller.signal)
      .then((response) => {
        if (active) setInterfaces(response)
      })
      .catch((caught: unknown) => {
        if (!active) return
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        setInterfacesError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoadingInterfaces(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [tab, deviceId, interfacesKey])

  if (!publicId) {
    return (
      <p role="alert" className={styles.form.notice}>
        Invalid device link.
      </p>
    )
  }

  if (isLoading && device === null) {
    return (
      <div className="grid gap-4">
        <div className="h-24 animate-pulse rounded-2xl bg-[var(--bg-soft)]" />
        <div className="h-72 animate-pulse rounded-2xl bg-[var(--bg-soft)]" />
      </div>
    )
  }

  if (device === null) {
    return (
      <div className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] px-6 py-14 text-center">
        <p className={`m-0 font-semibold ${styles.text.h3}`}>Device not found</p>
        <p className="m-0 mt-1 text-sm text-[var(--muted)]">
          {error ?? 'The device may have been deleted.'}
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <DeviceDetailsHeader
        device={device}
        overview={overview}
        radiusServerStatus={radiusServerStatus}
        activeTab={tab}
        isRefreshing={isRefreshing}
        overviewError={overviewError}
        onSelectTab={setTab}
        onRefresh={refresh}
      />

      <div>
        {tab === 'overview' ? (
          <OverviewTab
            device={device}
            overview={overview}
            isLoading={isLoading}
            radiusServerStatus={radiusServerStatus}
          />
        ) : null}

        {tab === 'interfaces' ? (
          <InterfacesTab
            data={interfaces}
            isLoading={isLoadingInterfaces}
            error={interfacesError}
            onRefresh={() => setInterfacesKey((key) => key + 1)}
          />
        ) : null}

        {tab === 'topology' ? <TopologyTab device={device} /> : null}

        {tab === 'files' ? <FlashFilesTab deviceId={device.id} /> : null}

        {tab === 'hotspot' ? <HotspotNetworkTab deviceId={device.id} /> : null}
        {tab === 'walled-garden' ? <WalledGardenTab deviceId={device.id} /> : null}
        {tab === 'wireless' ? <WirelessTab deviceId={device.id} /> : null}
        {tab === 'backup' ? <BackupsTab deviceId={device.id} /> : null}
        {tab === 'logs' ? <LogsTab deviceId={device.id} /> : null}
      </div>
    </div>
  )
}
