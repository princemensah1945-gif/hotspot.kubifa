/** Five live-session metric cards. */

import { StatCard } from '@/core/ui/stats'
import type { SessionSummary } from '@/sessions/service/sessionService'

export interface SessionStatsProps {
  summary: SessionSummary
}

export function SessionStats({ summary }: SessionStatsProps) {
  return (
    <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-6">
      <StatCard
        label="Total Online"
        value={summary.total_online}
        hint="Devices currently on the network"
      />
      <StatCard
        label="Active Browsing"
        value={summary.active}
        hint="Logged in and passing traffic"
      />
      <StatCard
        label="Idle"
        value={summary.idle}
        hint="Logged in but no recent traffic"
      />
      <StatCard
        label="No Login"
        value={summary.no_login}
        hint="Connected to Wi-Fi, not signed in"
      />
      <StatCard
        label="Bypassed"
        value={summary.bypassed}
        hint="Login skipped by IP binding"
      />
      <StatCard
        label="Overloaded Routers"
        value={summary.overloaded_routers}
        hint="At or above configured capacity"
      />
    </section>
  )
}
