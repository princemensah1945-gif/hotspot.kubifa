/**
 * RADIUS table - mirrors `branches/component/BranchTable.tsx`.
 *
 * Status is rendered with the shared `RadiusStatusBadge`, the same component
 * the dashboard's Branch Quick View uses, so the Registry stays the single
 * source of both the value and its style.
 */

import { Activity, Eye, Pencil, Plus, ShieldCheck, Trash2, Upload } from 'lucide-react'
import type { ReactNode } from 'react'

import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { StatusBadge } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import { styles } from '@/core/global_theme/styles'
import { RadiusStatusBadge } from '@/radius/component/RadiusStatusBadge'
import type { RadiusConfig } from '@/radius/service/radiusService'

export interface RadiusTableProps {
  configs: RadiusConfig[]
  isLoading: boolean
  busyId: number | null
  probingId: number | null
  onView: (config: RadiusConfig) => void
  onEdit: (config: RadiusConfig) => void
  onProbe: (config: RadiusConfig) => void
  onApply: (config: RadiusConfig) => void
  onDelete: (config: RadiusConfig) => void
  onAdd: () => void
  title?: ReactNode
  actions?: ReactNode
  notice?: ReactNode
}

function formatDate(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString()
}

export function RadiusTable({
  configs,
  isLoading,
  busyId,
  probingId,
  onView,
  onEdit,
  onProbe,
  onApply,
  onDelete,
  onAdd,
  title,
  actions,
  notice,
}: RadiusTableProps) {
  const columns: TableColumn<RadiusConfig>[] = [
    {
      key: 'name',
      header: 'Configuration',
      render: (config) => (
        <>
          <p className={styles.table.cellActive}>{config.name}</p>
          <p className={styles.table.cellMuted}>
            Checked {formatDate(config.last_checked)}
          </p>
        </>
      ),
    },
    {
      key: 'server',
      header: 'Server',
      render: (config) => (
        <span className={`${styles.table.cellActive} font-mono`}>
          {config.server_ip}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (config) => <RadiusStatusBadge status={config.status} />,
    },
    {
      key: 'ports',
      header: 'Ports',
      render: (config) => (
        <span className={styles.table.cellMuted}>
          auth {config.auth_port} · acct {config.acct_port}
        </span>
      ),
    },
    {
      key: 'default',
      header: 'Default',
      render: (config) =>
        config.is_default ? (
          <StatusBadge label="Default" tone="active" />
        ) : (
          <StatusBadge label="Custom" tone="unknown" />
        ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (config) => {
        const isBusy = busyId === config.id
        const isProbing = probingId === config.id
        return (
          <TableActions>
            <ActionIconButton
              icon={Eye}
              tone="view"
              label={`View ${config.name}`}
              title="View configuration"
              onClick={() => onView(config)}
            />
            <ActionIconButton
              icon={Pencil}
              tone="edit"
              label={`Edit ${config.name}`}
              title="Edit configuration"
              onClick={() => onEdit(config)}
            />
            <ActionIconButton
              icon={Activity}
              tone="view"
              label={`Probe ${config.name} now`}
              title="Probe now (Status-Server)"
              disabled={isProbing || isBusy}
              onClick={() => onProbe(config)}
            />
            <ActionIconButton
              icon={Upload}
              tone="enable"
              label={`Apply ${config.name}`}
              title="Apply to devices"
              disabled={isBusy}
              onClick={() => onApply(config)}
            />
            <ActionIconButton
              icon={Trash2}
              tone="delete"
              label={
                config.is_default
                  ? `${config.name} is the default and cannot be deleted`
                  : `Delete ${config.name}`
              }
              title={
                config.is_default
                  ? 'The default configuration cannot be deleted'
                  : 'Delete configuration'
              }
              disabled={config.is_default || isBusy}
              onClick={() => onDelete(config)}
            />
          </TableActions>
        )
      },
    },
  ]

  return (
    <Table
      columns={columns}
      rows={configs}
      getRowKey={(config) => config.id}
      isLoading={isLoading}
      loadingRows={3}
      rowClassName="transition hover:bg-[var(--bg-soft)]"
      tableClassName="min-w-[960px]"
      title={title}
      actions={actions}
      notice={notice}
      emptyState={
        <div className="mx-auto grid max-w-sm place-items-center text-center">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-[var(--bg-soft)] text-[var(--muted)]">
            <ShieldCheck className="h-6 w-6" aria-hidden="true" />
          </span>
          <p className="m-0 mt-4 font-semibold text-[var(--main-dark)]">
            No radius configurations
          </p>
          <p className="m-0 mt-1 text-sm text-[var(--muted)]">
            The default server is seeded from .env on first boot; add another here.
          </p>
          <button
            type="button"
            onClick={onAdd}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            New Configuration
          </button>
        </div>
      }
    />
  )
}
