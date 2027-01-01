import { Building2, Copy, Eye, Pencil, Plus, Power, RefreshCw, Trash2 } from 'lucide-react'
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
  onCopyPortal?: (branch: Branch) => void
  onRegeneratePortal?: (branch: Branch) => void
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
  onCopyPortal,
  onRegeneratePortal,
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
          {branch.branch_slug && branch.portal_key ? (
            <p className={`${styles.table.cellMuted} font-mono text-[11px]`}>
              /{branch.branch_slug}/{branch.portal_key.slice(0, 8)}…
            </p>
          ) : null}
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
      key: 'hotspot_subnets',
      header: 'Hotspot Subnets',
      render: (branch) => {
        const subnets = branch.hotspot_subnets
        if (subnets.length === 0) {
          return <StatusBadge label="Unknown" tone="unknown" />
        }
        const visible = subnets.slice(0, 3)
        const remaining = subnets.slice(3)
        return (
          <div
            className="flex flex-col items-start gap-0.5"
            title={subnets.join('\n')}
          >
            {visible.map((subnet) => (
              <span
                key={subnet}
                className="font-mono text-xs font-semibold text-[var(--main-dark)]"
              >
                {subnet}
              </span>
            ))}
            {remaining.length > 0 ? (
              <span
                className="cursor-help font-mono text-xs font-bold leading-none text-[var(--muted)]"
                title={remaining.join('\n')}
                aria-label={`More hotspot subnets: ${remaining.join(', ')}`}
              >
                …
              </span>
            ) : null}
          </div>
        )
      },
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
      key: 'free_trial',
      header: 'Claims / Daily Trial Cap',
      render: (branch) => {
        if (
          branch.free_trial_daily_cap === null ||
          branch.free_trial_claims === null
        ) {
          return <StatusBadge label="Unknown" tone="unknown" />
        }
        const cap = Math.max(1, branch.free_trial_daily_cap)
        const percent = Math.min(
          100,
          Math.round((branch.free_trial_claims / cap) * 100),
        )
        const isActive = branch.free_trial_status === 'ACTIVE'
        return (
          <div className="min-w-[125px]">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span
                className={`font-mono font-semibold ${
                  isActive
                    ? 'text-[var(--main-dark)]'
                    : 'text-[var(--muted)]'
                }`}
              >
                {branch.free_trial_claims}/{branch.free_trial_daily_cap}
              </span>
              <span className="text-[var(--muted)]">{percent}%</span>
            </div>
            <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-soft)]">
              <div
                className={`h-full rounded-full transition-[width] ${
                  isActive
                    ? 'bg-[var(--success)]'
                    : 'bg-[var(--muted)]'
                }`}
                style={{ width: `${percent}%` }}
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
            {onCopyPortal && branch.portal_url ? (
              <ActionIconButton
                icon={Copy}
                tone="view"
                label={`Copy portal URL for ${branch.name}`}
                title="Copy public portal URL"
                onClick={() => onCopyPortal(branch)}
              />
            ) : null}
            {onRegeneratePortal ? (
              <ActionIconButton
                icon={RefreshCw}
                tone="edit"
                label={`Regenerate portal key for ${branch.name}`}
                title="Regenerate portal key"
                disabled={isBusy}
                onClick={() => onRegeneratePortal(branch)}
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
      tableClassName="min-w-[1200px]"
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

