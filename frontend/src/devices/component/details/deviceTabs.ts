/**
 * Device details sections.
 *
 * The list drives the header's 3-dot menu (the sidebar was removed); `available`
 * is false for sections that do not have a panel yet, so the menu can mark them
 * "soon" instead of silently doing nothing.
 */

import {
  FileCode,
  HardDrive,
  LayoutDashboard,
  Network,
  Radio,
  ScrollText,
  Share2,
  ShieldCheck,
  Wifi,
} from 'lucide-react'
import type { ComponentType } from 'react'

export type DeviceTabId =
  | 'overview'
  | 'interfaces'
  | 'topology'
  | 'hotspot'
  | 'walled-garden'
  | 'wireless'
  | 'backup'
  | 'logs'
  | 'files'

export interface DeviceTabDef {
  id: DeviceTabId
  label: string
  icon: ComponentType<{ className?: string }>
  /** False => the panel renders a "coming soon" placeholder. */
  available: boolean
}

export const DEVICE_TABS: DeviceTabDef[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard, available: true },
  { id: 'interfaces', label: 'Interfaces', icon: Network, available: true },
  {
    id: 'topology',
    label: 'Infrastructure Topology',
    icon: Share2,
    available: true,
  },
  { id: 'files', label: 'Flash / Files', icon: FileCode, available: true },
  { id: 'hotspot', label: 'Hotspot & Network', icon: Wifi, available: true },
  {
    id: 'walled-garden',
    label: 'Walled Garden',
    icon: ShieldCheck,
    available: true,
  },
  { id: 'wireless', label: 'Wireless', icon: Radio, available: true },
  { id: 'backup', label: 'Backup', icon: HardDrive, available: true },
  { id: 'logs', label: 'Logs', icon: ScrollText, available: true },
]
