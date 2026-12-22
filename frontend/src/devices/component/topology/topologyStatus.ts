import type { StatusTone } from '@/core/ui/status'
import type { TopologyNode } from '@/devices/service/deviceService'

const STATUS_TONES: Record<string, StatusTone> = {
  ONLINE: 'active',
  OFFLINE: 'danger',
  UNKNOWN: 'unknown',
}

export function isUnmanagedNode(node: Pick<TopologyNode, 'device_type'>): boolean {
  return node.device_type === 'unmanaged_switch'
}

export function topologyStatusLabel(node: TopologyNode): string {
  return isUnmanagedNode(node) ? 'NO TELEMETRY' : node.status
}

export function topologyStatusTone(node: TopologyNode): StatusTone {
  if (isUnmanagedNode(node)) return 'unknown'
  return STATUS_TONES[node.status] ?? 'unknown'
}

function parseCheckTime(value: string): number {
  const iso = /[Zz]|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`
  const parsed = new Date(iso)
  return parsed.getTime()
}

export function latestLastCheck(nodes: TopologyNode[]): string | null {
  let latest: string | null = null
  let latestTime = Number.NEGATIVE_INFINITY
  for (const node of nodes) {
    if (!node.last_check) continue
    const time = parseCheckTime(node.last_check)
    if (!Number.isNaN(time) && time > latestTime) {
      latest = node.last_check
      latestTime = time
    }
  }
  return latest
}

export function formatLastCheck(value: string | null): string {
  if (!value) return 'Never checked'
  const parsed = new Date(parseCheckTime(value))
  if (Number.isNaN(parsed.getTime())) return 'Never checked'
  return parsed.toLocaleString()
}
