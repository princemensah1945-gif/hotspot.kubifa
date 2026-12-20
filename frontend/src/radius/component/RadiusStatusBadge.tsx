/**
 * RADIUS server status pill - the single renderer for `radius_configs.status`.
 *
 * The RADIUS Registry and the dashboard's Branch Quick View both render this,
 * so an ACTIVE server can never be green on one page and grey on the other:
 * the tone mapping lives here once.
 */

import { StatusBadge, type StatusTone } from '@/core/ui/status'
import type { RadiusStatus } from '@/radius/service/radiusService'

export const RADIUS_STATUS_TONES: Record<RadiusStatus, StatusTone> = {
  ACTIVE: 'active',
  UNREACHABLE: 'danger',
  UNKNOWN: 'unknown',
}

export interface RadiusStatusBadgeProps {
  /** `radius_configs.status` (ACTIVE / UNREACHABLE / UNKNOWN). */
  status: string
}

export function RadiusStatusBadge({ status }: RadiusStatusBadgeProps) {
  return (
    <StatusBadge
      label={status}
      tone={RADIUS_STATUS_TONES[status as RadiusStatus] ?? 'unknown'}
    />
  )
}
