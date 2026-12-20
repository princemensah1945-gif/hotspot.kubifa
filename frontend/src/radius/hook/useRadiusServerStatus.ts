/**
 * RADIUS server health shared by the Device Registry and device details.
 *
 * The RADIUS Registry (`radius_configs.status`) is the single source of truth.
 * A device being offline is a DEVICE condition - it is shown in the Status
 * column and must never rewrite the server's health, otherwise the Device
 * Registry and the dashboard's Branch Quick View disagree.
 */

import { useRadiusConfigs } from '@/radius/hook/useRadiusConfigs'
import type { RadiusStatus } from '@/radius/service/radiusService'

/** Status of the default RADIUS config (fallback: first config, else UNKNOWN). */
export function useRadiusServerStatus(): RadiusStatus {
  const { configs } = useRadiusConfigs()
  return (
    configs.find((config) => config.is_default)?.status ??
    configs[0]?.status ??
    'UNKNOWN'
  )
}
