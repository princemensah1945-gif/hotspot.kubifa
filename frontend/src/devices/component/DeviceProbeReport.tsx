/**
 * Renders the 7-step health gate report.
 *
 * Used by the form's "Test connection" panel and by the persisted probe modal,
 * so both surfaces always show exactly what the backend returned.
 */

import type { HealthReport, HealthStep } from '@/devices/service/deviceService'
import { StatusBadge } from '@/core/ui/status'
import { styles } from '@/core/global_theme/styles'

const STEP_LABELS: Record<string, string> = {
  api_reachability: 'API reachability',
  api_auth: 'API login',
  service_check: 'Service check',
  lan_discovery: 'LAN discovery',
  hotspot_discovery: 'Hotspot discovery',
  radius_nas_check: 'RADIUS NAS check',
  internet_check: 'Internet check',
}

function stepLabel(step: HealthStep): string {
  return STEP_LABELS[step.name] ?? step.name
}

/** Addresses the step discovered, when it reports any. */
function discovered(step: HealthStep): string | null {
  const { addresses } = step.data
  if (!Array.isArray(addresses) || addresses.length === 0) return null
  return addresses.map((value) => String(value)).join(', ')
}

export interface DeviceProbeReportProps {
  report: HealthReport
}

export function DeviceProbeReport({ report }: DeviceProbeReportProps) {
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[var(--bg-soft)] px-3.5 py-2.5">
        <p className={`m-0 ${styles.text.label}`}>
          {report.passed_steps}/{report.total_steps} steps passed · {report.host_ip}
        </p>
        <StatusBadge
          label={report.ok ? 'Gate passed' : `${report.total_steps - report.passed_steps} failing`}
          tone={report.ok ? 'active' : 'danger'}
        />
      </div>

      <ol className="m-0 grid list-none gap-2 p-0">
        {report.steps.map((step) => {
          const addresses = discovered(step)
          return (
            <li
              key={step.step}
              className="rounded-lg border border-[var(--text)] px-3.5 py-2.5"
            >
              <div className="flex items-start justify-between gap-3">
                <p className="m-0 text-sm font-semibold text-[var(--main-dark)]">
                  <span className="mr-2 font-mono text-[var(--muted)]">{step.step}.</span>
                  {stepLabel(step)}
                </p>
                <StatusBadge
                  label={step.ok ? 'Pass' : 'Fail'}
                  tone={step.ok ? 'active' : 'danger'}
                />
              </div>
              <p className="m-0 mt-1 text-xs text-[var(--muted)]">{step.detail}</p>
              {addresses ? (
                <p className="m-0 mt-1 font-mono text-[11px] text-[var(--main-dark)]">
                  {addresses}
                </p>
              ) : null}
            </li>
          )
        })}
      </ol>
    </div>
  )
}
