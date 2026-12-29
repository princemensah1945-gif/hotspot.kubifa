/**
 * Admin navigation configuration.
 *
 * Kept separate from the layout so the sidebar structure can evolve without
 * touching the shell. Values here are the single source of truth.
 */

import {
  Activity,
  Bell,
  Building2,
  FileCode2,
  LayoutDashboard,
  ListChecks,
  Network,
  Router,
  ShieldCheck,
  Tag,
  Ticket,
  Wallet,
} from 'lucide-react'
import type { ComponentType } from 'react'
import { NavLink } from 'react-router-dom'

export type IconComponent = ComponentType<{ className?: string }>

export interface NavItem {
  label: string
  icon: IconComponent
  to?: string
}

export interface NavGroup {
  label: string
  items: NavItem[]
}

export const NAV_GROUPS: NavGroup[] = [
  {
    label: 'Core',
    items: [
      { label: 'Overview', icon: LayoutDashboard, to: '/dashboard' },
      { label: 'Plans', icon: Tag, to: '/plans' },
      { label: 'Vouchers', icon: Ticket, to: '/vouchers' },
      { label: 'Finance', icon: Wallet, to: '/finance' },
    ],
  },
  {
    label: 'Infrastructure',
    items: [
      { label: 'Devices', icon: Router, to: '/devices' },
      { label: 'Branches', icon: Building2, to: '/branches' },
      { label: 'Live Sessions', icon: Activity, to: '/sessions' },
      { label: 'VPN', icon: Network, to: '/vpn' },
      // { label: 'Network Health', icon: HeartPulse },
      // { label: 'Audit', icon: FileClock },
    ],
  },
  {
    label: 'Configuration',
    items: [
      { label: 'Templates', icon: FileCode2, to: '/templates' },
      { label: 'Radius', icon: ShieldCheck, to: '/radius' },
    ],
  },
  {
    label: 'Ops',
    items: [
      { label: 'Alerts', icon: Bell, to: '/alerts' },
      {
        label: 'Schedules & Logs',
        icon: ListChecks,
        to: '/schedules',
      },
    ],
  },
]

export function SidebarNav() {
  return (
    <nav className="flex-1 overflow-y-auto px-3 pb-4 pt-4">
      {NAV_GROUPS.map((group) => (
        <div key={group.label} className="mt-5 first:mt-0">
          <p className="m-0 px-3 text-[10px] font-semibold uppercase tracking-[0.2em] text-white/60">
            {group.label}
          </p>
          <ul className="m-0 mt-2 grid list-none gap-1 p-0">
            {group.items.map((item) => (
              <li key={item.label}>
                {item.to ? (
                  <NavLink
                    to={item.to}
                    className={({ isActive }) =>
                      `group flex items-center gap-3 rounded-lg p-4 text-sm font-medium no-underline transition ${
                        isActive
                          ? 'bg-emerald-900 text-emerald-300'
                          : 'text-white hover:bg-white/5'
                      }`
                    }
                  >
                    <span className="grid h-5 w-5 shrink-0 place-items-center">
                      <item.icon className="h-4 w-4" />
                    </span>
                    <span className="truncate">{item.label}</span>
                  </NavLink>
                ) : (
                  <span
                    aria-disabled="true"
                    title="Coming soon"
                    className="flex cursor-not-allowed items-center gap-3 rounded-lg p-4 text-sm font-medium text-white/60"
                  >
                    <span className="grid h-5 w-5 shrink-0 place-items-center">
                      <item.icon className="h-4 w-4" />
                    </span>
                    <span className="truncate">{item.label}</span>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  )
}
