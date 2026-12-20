import { Building2, Eye, Pencil, Plus, Power, Trash2 } from 'lucide-react'
import type { ReactNode } from 'react'

import type { Branch, BranchDeviceStatus } from '@/branches/service/branchService'
import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import { styles } from '@/core/global_theme/styles'

// The branch row mirrors the status of the router registered for it.
const DEVICE_STATUS_TONES: Record<BranchDeviceStatus, StatusTone> = {
  ACTIVE: 'active',
  INACTIVE: 'danger',
  UNREACHABLE: 'danger',
  UNKNOWN: 'unknown',
}

export interface BranchTableProps {
  branches: Branch[]
  isLoading: boolean
  busyId: number | null
  onEdit: (branch: Branch) => void
  onToggle: (branch: Branch) => void
  onAdd: () => void
  onView?: (branch: Branch) => void
  onDelete?: (branch: Branch) => void
  title?: ReactNode
  actions?: ReactNode
  notice?: ReactNode
}

function capacity(
  branch: Branch,
): { current: number; maximum: string; percent: number } | null {
  if (branch.max_clients === null || branch.max_clients <= 0) return null
  const current = branch.active_sessions ?? 0
  const percent = Math.min(100, Math.round((current / branch.max_clients) * 100))
  return { current, maximum: String(branch.max_clients), percent }
}

export function BranchTable({
  branches,
  isLoading,
  busyId,
  onEdit,
  onToggle,
  onAdd,
  onView,
  onDelete,
  title,
  actions,
  notice,
}: BranchTableProps) {
  const columns: TableColumn<Branch>[] = [
    {
      key: 'branch',
      header: 'Branch',
      render: (branch) => (
        <>
          <p className={styles.table.cellActive}>
            {branch.name}
          </p>
          <p className={styles.table.cellMuted}>
            {branch.timezone}
          </p>
        </>
      ),
    },
    {
      key: 'location',
      header: 'Location',
      render: (branch) => <span className={styles.table.cellActive}>{branch.location}</span>,
    },
    {
      key: 'device_ip',
      header: 'Device IP',
      render: (branch) =>
        branch.device_ip ? (
          <span className={styles.table.cellActive}>{branch.device_ip}</span>
        ) : (
          <StatusBadge label="Unknown" tone="unknown" />
        ),
    },
    {
      key: 'capacity',
      header: 'Capacity',
      render: (branch) => {
        const usage = capacity(branch)
        if (!usage) {
          return <StatusBadge label="Unknown" tone="unknown" />
        }
        return (
          <div className="min-w-[120px]">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="font-mono font-semibold text-[var(--main-dark)]">
                {usage.current}/{usage.maximum}
              </span>
              <span className="text-[var(--muted)]">{usage.percent}%</span>
            </div>
            <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-soft)]">
              <div
                className="h-full rounded-full bg-[var(--accent)] transition-[width]"
                style={{ width: `${usage.percent}%` }}
              />
            </div>
          </div>
        )
      },
    },
    {
      key: 'status',
      header: 'Status',
      render: (branch) => (
        <StatusBadge
          label={branch.device_status}
          tone={DEVICE_STATUS_TONES[branch.device_status]}
        />
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (branch) => {
        const isBusy = busyId === branch.id
        return (
          <TableActions>
            {onView ? (
              <ActionIconButton
                icon={Eye}
                tone="view"
                label={`View ${branch.name}`}
                title="View branch"
                onClick={() => onView(branch)}
              />
            ) : null}
            <ActionIconButton
              icon={Pencil}
              tone="edit"
              label={`Edit ${branch.name}`}
              title="Edit branch"
              onClick={() => onEdit(branch)}
            />
            <ActionIconButton
              icon={Power}
              tone={branch.is_active ? 'disable' : 'enable'}
              label={
                branch.is_active ? `Disable ${branch.name}` : `Enable ${branch.name}`
              }
              title={branch.is_active ? 'Disable branch' : 'Enable branch'}
              disabled={isBusy}
              onClick={() => onToggle(branch)}
            />
            {onDelete ? (
              <ActionIconButton
                icon={Trash2}
                tone="delete"
                label={`Delete ${branch.name}`}
                title="Delete branch"
                disabled={isBusy}
                onClick={() => onDelete(branch)}
              />
            ) : null}
          </TableActions>
        )
      },
    },
  ]

  return (
    <Table
      columns={columns}
      rows={branches}
      getRowKey={(branch) => branch.id}
      isLoading={isLoading}
      loadingRows={4}
      limit={10}
      rowClassName="transition hover:bg-[var(--bg-soft)]"
      tableClassName="min-w-[900px]"
      title={title}
      actions={actions}
      notice={notice}
      emptyState={
        <div className="mx-auto grid max-w-sm place-items-center text-center">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-[var(--bg-soft)] text-[var(--muted)]">
            <Building2 className="h-6 w-6" aria-hidden="true" />
          </span>
          <p className="m-0 mt-4 font-semibold text-[var(--main-dark)]">
            No branches registered
          </p>
          <p className="m-0 mt-1 text-sm text-[var(--muted)]">
            Add the first business location to start selling plans and vouchers.
          </p>
          <button
            type="button"
            onClick={onAdd}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add Branch
          </button>
        </div>
      }
    />
  )
}

