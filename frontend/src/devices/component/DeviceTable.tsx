import { Eye, HeartPulse, Pencil, Plus, Power, Router, Trash2, Users } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

import type { Device, DeviceStatus } from '@/devices/service/deviceService'
import { DiscoveryCell } from '@/devices/component/DiscoveryCell'
import type { RadiusStatus as RadiusHealthStatus } from '@/radius/service/radiusService'
import { RadiusStatusBadge } from '@/radius/component/RadiusStatusBadge'
import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import { styles } from '@/core/global_theme/styles'

export interface DeviceTableProps {
  devices: Device[]
  isLoading: boolean
  busyId: number | null
  /**
   * Health of the RADIUS server, straight from the RADIUS Registry. Rendered
   * verbatim on every row (same badge and tone as the registry page), so an
   * offline device never fakes a RADIUS outage.
   */
  radiusServerStatus: RadiusHealthStatus
  onView: (device: Device) => void
  onEdit: (device: Device) => void
  onProbe: (device: Device) => void
  onSessions: (device: Device) => void
  onToggle: (device: Device) => void
  onDelete: (device: Device) => void
  onAdd: () => void
  title?: ReactNode
  actions?: ReactNode
  notice?: ReactNode
}

// Same tones as the Branch Registry so both tables read identically.
const STATUS_TONES: Record<DeviceStatus, StatusTone> = {
  ACTIVE: 'active',
  INACTIVE: 'danger',
  UNREACHABLE: 'danger',
}

// Status of the RADIUS server itself is rendered by `RadiusStatusBadge` -
// the single tone map shared with the RADIUS Registry page.

function lastChecked(value: string | null): string {
  if (!value) return 'Never checked'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return 'Never checked'
  return `Checked ${parsed.toLocaleString()}`
}

export function DeviceTable({
  devices,
  isLoading,
  busyId,
  radiusServerStatus,
  onView,
  onEdit,
  onProbe,
  onSessions,
  onToggle,
  onDelete,
  onAdd,
  title,
  actions,
  notice,
}: DeviceTableProps) {
  const columns: TableColumn<Device>[] = [
    {
      key: 'device',
      header: 'Device',
      render: (device) => (
        <>
          <Link
            to={`/devices/${device.public_id}`}
            className="m-0 font-mono font-semibold text-[var(--main-dark)] no-underline transition hover:text-[var(--accent)]"
          >
            {device.host_ip}
          </Link>
          <p className={styles.table.cellMuted}>
            {device.os_version ?? 'RouterOS version unknown'}
          </p>
        </>
      ),
    },
    {
      key: 'branch',
      header: 'Branch',
      render: (device) => (
        <span className={styles.table.cellActive}>
          {device.branch_name ?? `Branch #${device.branch_id}`}
        </span>
      ),
    },
    {
      key: 'transport',
      header: 'Transport',
      render: (device) => (
        <>
          <p className={styles.table.cellActive}>
            {device.protocol === 'rest' ? 'REST API' : 'Binary API'}
          </p>
          <p className={`${styles.table.cellMuted} font-mono`}>
            {device.host_ip}:{device.api_port}
          </p>
        </>
      ),
    },
    {
      key: 'discovery',
      header: 'Discovery',
      // One-line LAN/HOT counts; the full address lists live in the hover card.
      render: (device) => <DiscoveryCell device={device} />,
    },
    {
      key: 'radius',
      header: 'RADIUS',
      render: (device) => (
        <div className="flex flex-col items-start gap-1">
          <div
            className="flex flex-wrap items-center gap-1.5"
            title="RADIUS server status (read from the RADIUS Registry)"
          >
            <RadiusStatusBadge status={radiusServerStatus} />
          </div>
          <span className={`${styles.table.cellMuted} font-mono`}>{device.nas_address}</span>
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (device) => (
        <div className="flex flex-col items-start gap-1">
          <StatusBadge label={device.status} tone={STATUS_TONES[device.status]} />
          <span className={styles.table.cellMuted}>{lastChecked(device.last_check)}</span>
        </div>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (device) => {
        const isBusy = busyId === device.id
        return (
          <TableActions>
            <ActionIconButton
              icon={Eye}
              tone="view"
              label={`View details for ${device.host_ip}`}
              title="Device details"
              onClick={() => onView(device)}
            />
            <ActionIconButton
              icon={HeartPulse}
              tone="enable"
              label={`Probe ${device.host_ip}`}
              title="Run 7-step health check"
              disabled={isBusy}
              onClick={() => onProbe(device)}
            />
            <ActionIconButton
              icon={Users}
              tone="view"
              label={`Sessions on ${device.host_ip}`}
              title="Active sessions"
              disabled={isBusy}
              onClick={() => onSessions(device)}
            />
            <ActionIconButton
              icon={Pencil}
              tone="edit"
              label={`Edit ${device.host_ip}`}
              title="Edit device"
              disabled={isBusy}
              onClick={() => onEdit(device)}
            />
            <ActionIconButton
              icon={Power}
              tone={device.status === 'INACTIVE' ? 'enable' : 'disable'}
              label={
                device.status === 'INACTIVE'
                  ? `Enable ${device.host_ip}`
                  : `Deactivate ${device.host_ip}`
              }
              title={device.status === 'INACTIVE' ? 'Enable device' : 'Deactivate device'}
              disabled={isBusy}
              onClick={() => onToggle(device)}
            />
            <ActionIconButton
              icon={Trash2}
              tone="delete"
              label={`Delete ${device.host_ip}`}
              title="Delete device"
              disabled={isBusy}
              onClick={() => onDelete(device)}
            />
          </TableActions>
        )
      },
    },
  ]

  return (
    <Table
      columns={columns}
      rows={devices}
      getRowKey={(device) => device.id}
      isLoading={isLoading}
      loadingRows={4}
      limit={10}
      rowClassName="transition hover:bg-[var(--bg-soft)]"
      tableClassName="min-w-[1100px]"
      title={title}
      actions={actions}
      notice={notice}
      emptyState={
        <div className="mx-auto grid max-w-sm place-items-center text-center">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-[var(--bg-soft)] text-[var(--muted)]">
            <Router className="h-6 w-6" aria-hidden="true" />
          </span>
          <p className="m-0 mt-4 font-semibold text-[var(--main-dark)]">
            No devices registered
          </p>
          <p className="m-0 mt-1 text-sm text-[var(--muted)]">
            Add the first MikroTik router and the dashboard will register it with
            FreeRADIUS automatically.
          </p>
          <button
            type="button"
            onClick={onAdd}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add Device
          </button>
        </div>
      }
    />
  )
}
