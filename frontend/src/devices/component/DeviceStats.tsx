import type { DeviceSummary } from '@/devices/service/deviceService'
import { StatCard } from '@/core/ui/stats'

interface DeviceStatsProps {
  summary: DeviceSummary
}

export function DeviceStats({ summary }: DeviceStatsProps) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard label="Total Devices" value={summary.total} hint="Registered" />
      <StatCard label="Active" value={summary.active} hint="Gate passed" />
      <StatCard label="Unreachable" value={summary.unreachable} hint="Offline" />
      <StatCard label="Inactive" value={summary.inactive} hint="Disabled" />
    </div>
  )
}
