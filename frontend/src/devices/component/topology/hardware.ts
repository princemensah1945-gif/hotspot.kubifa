import type { InfrastructureDeviceType } from '@/devices/service/deviceService'

export interface HardwarePreset {
  value: InfrastructureDeviceType
  label: string
  kindLabel: string
  image: string
  requiresIp: boolean
}

export const HARDWARE_PRESETS: HardwarePreset[] = [
  {
    value: 'mikrotik_hap_ax3',
    label: 'MikroTik hAP ax3',
    kindLabel: 'Router',
    image: '/hardware/mikrotik-hap-ax3.png',
    requiresIp: true,
  },
  {
    value: 'cudy_ax3000_outdoor_ap',
    label: 'Cudy AX3000 Outdoor AP',
    kindLabel: 'Access Point',
    image: '/hardware/cudy-ax3000-outdoor-ap.png',
    requiresIp: true,
  },
  {
    value: 'cudy_8port_managed_switch',
    label: 'Cudy 8-Port Managed Switch',
    kindLabel: 'Managed Switch',
    image: '/hardware/cudy-8port-managed-switch.jpg',
    requiresIp: true,
  },
  {
    value: 'unmanaged_switch',
    label: 'Unmanaged Switch',
    kindLabel: 'Unmanaged Switch',
    image: '/hardware/unmanaged-switch.svg',
    requiresIp: false,
  },
  {
    value: 'point_to_point',
    label: 'Point-to-Point',
    kindLabel: 'PtP Radio',
    image: '/hardware/point-to-point.svg',
    requiresIp: true,
  },
]

export const HARDWARE_BY_TYPE: Record<InfrastructureDeviceType, HardwarePreset> =
  Object.fromEntries(HARDWARE_PRESETS.map((preset) => [preset.value, preset])) as Record<
    InfrastructureDeviceType,
    HardwarePreset
  >

export function hardwareFor(type: string): HardwarePreset {
  return (
    HARDWARE_BY_TYPE[type as InfrastructureDeviceType] ?? {
      value: 'unmanaged_switch',
      label: type,
      kindLabel: 'Infrastructure',
      image: '/hardware/unmanaged-switch.svg',
      requiresIp: false,
    }
  )
}
