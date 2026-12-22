import { Pencil, Plus, Power, Tag, Trash2 } from 'lucide-react'
import type { ReactNode } from 'react'

import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { styles } from '@/core/global_theme/styles'
import { StatusBadge } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import {
  formatDuration,
  formatPrice,
  type Plan,
} from '@/plans/service/planService'

export interface PlanTableProps {
  plans: Plan[]
  branchName: (branchId: number) => string
  isLoading: boolean
  busyId: number | null
  onEdit: (plan: Plan) => void
  onToggle: (plan: Plan) => void
  onDelete: (plan: Plan) => void
  onAdd: () => void
  title?: ReactNode
  actions?: ReactNode
  notice?: ReactNode
}

export function PlanTable({
  plans,
  branchName,
  isLoading,
  busyId,
  onEdit,
  onToggle,
  onDelete,
  onAdd,
  title,
  actions,
  notice,
}: PlanTableProps) {
  const columns: TableColumn<Plan>[] = [
    {
      key: 'plan',
      header: 'Plan Name',
      render: (plan) => (
        <>
          <p className={styles.table.cellActive}>{plan.name}</p>
          <p className={styles.table.cellMuted}>{branchName(plan.branch_id)}</p>
        </>
      ),
    },
    {
      key: 'type',
      header: 'Type',
      render: (plan) => {
        const isFreeTrial = plan.plan_type === 'FREE_TRIAL'
        const badge = (
          <StatusBadge
            label={isFreeTrial ? 'FREE ' : 'PAID'}
            tone={isFreeTrial ? 'pending' : 'active'}
          />
        )
        return (
          <span
            className="inline-flex cursor-help"
            title={isFreeTrial ? '1 claim / phone & MAC' : undefined}
          >
            {badge}
          </span>
        )
      },
    },
    {
      key: 'price',
      header: 'Price',
      render: (plan) => (
        <span className={styles.table.cellActive}>{formatPrice(plan)}</span>
      ),
    },
    {
      key: 'duration',
      header: 'Duration',
      render: (plan) => (
        <div className="flex flex-col items-start gap-0.5">
          <span className={styles.table.cellActive}>{formatDuration(plan)}</span>
          <span className={`${styles.table.cellMuted} text-[11px]`}>
            Valid {plan.expiry_days} day{plan.expiry_days === 1 ? '' : 's'}
          </span>
        </div>
      ),
    },
    {
      key: 'idle_timeout',
      header: 'Idle Timeout',
      render: (plan) => (
        <span className={styles.table.cellActive}>
          {plan.idle_timeout_minutes !== null
            ? `${plan.idle_timeout_minutes}m`
            : '—'}
        </span>
      ),
    },
    {
      key: 'max_devices',
      header: 'Max Devices',
      render: (plan) => (
        <span className={styles.table.cellActive}>{plan.max_devices}</span>
      ),
    },
    {
      key: 'speed',
      header: 'Speed',
      render: (plan) => (
        <div className="flex flex-col items-start gap-0.5">
          <span className={styles.table.cellActive}>
            {plan.upload_speed_mbps}↑ / {plan.download_speed_mbps}↓ Mbps
          </span>
          {plan.burst_enabled ? (
            <span className={`${styles.table.cellMuted} text-[11px]`}>
              {plan.burst_multiplier
                ? `Burst ${plan.burst_multiplier}x`
                : 'Burst'}{' '}
              · {plan.burst_upload_mbps ?? plan.upload_speed_mbps}↑ /{' '}
              {plan.burst_download_mbps ?? plan.download_speed_mbps}↓ Mbps
            </span>
          ) : null}
        </div>
      ),
    },
    {
      key: 'data_cap',
      header: 'Data Cap / FUP',
      render: (plan) => {
        const cap =
          plan.data_limit_gb === null
            ? { label: 'Unlimited', className: styles.table.cellMuted }
            : { label: `${plan.data_limit_gb} GB`, className: styles.table.cellActive }
        return (
          <div className="flex flex-col items-start gap-1">
            <span className="whitespace-nowrap">
              <span className={cap.className}>{cap.label}</span>
              <span className={styles.table.cellMuted}> / </span>
              {plan.fup_enabled ? (
                <span className={styles.table.cellActive}>
                  FUP @ {plan.fup_trigger_gb ?? '—'} GB
                </span>
              ) : (
                <span className={styles.table.cellMuted}>-</span>
              )}
            </span>
            {plan.fup_enabled ? (
              <StatusBadge
                label={`Throttled to ${plan.fup_reduced_upload_mbps ?? '—'}↑/${plan.fup_reduced_download_mbps ?? '—'}↓ Mbps`}
                tone="pending"
                className="!normal-case whitespace-nowrap"
              />
            ) : null}
          </div>
        )
      },
    },
    {
      key: 'status',
      header: 'Status',
      render: (plan) => (
        <StatusBadge
          label={plan.is_active ? 'ACTIVE' : 'INACTIVE'}
          tone={plan.is_active ? 'active' : 'inactive'}
        />
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (plan) => {
        const isBusy = busyId === plan.id
        return (
          <TableActions>
            <ActionIconButton
              icon={Pencil}
              tone="edit"
              label={`Edit ${plan.name}`}
              title="Edit plan"
              onClick={() => onEdit(plan)}
            />
            <ActionIconButton
              icon={Power}
              tone={plan.is_active ? 'disable' : 'enable'}
              label={
                plan.is_active ? `Disable ${plan.name}` : `Enable ${plan.name}`
              }
              title={plan.is_active ? 'Disable plan' : 'Enable plan'}
              disabled={isBusy}
              onClick={() => onToggle(plan)}
            />
            <ActionIconButton
              icon={Trash2}
              tone="delete"
              label={`Delete ${plan.name}`}
              title="Delete plan"
              disabled={isBusy}
              onClick={() => onDelete(plan)}
            />
          </TableActions>
        )
      },
    },
  ]

  return (
    <Table
      columns={columns}
      rows={plans}
      getRowKey={(plan) => plan.id}
      isLoading={isLoading}
      loadingRows={4}
      limit={10}
      rowClassName="transition hover:bg-[var(--bg-soft)]"
      tableClassName="min-w-[1120px]"
      title={title}
      actions={actions}
      notice={notice}
      emptyState={
        <div className="mx-auto grid max-w-sm place-items-center text-center">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-[var(--bg-soft)] text-[var(--muted)]">
            <Tag className="h-6 w-6" aria-hidden="true" />
          </span>
          <p className="m-0 mt-4 font-semibold text-[var(--main-dark)]">
            No plans yet
          </p>
          <p className="m-0 mt-1 text-sm text-[var(--muted)]">
            Create a plan so this branch can sell vouchers.
          </p>
          <button
            type="button"
            onClick={onAdd}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Create Plan
          </button>
        </div>
      }
    />
  )
}
