import { Ban, Eye, Plus, Printer, Ticket } from 'lucide-react'
import type { ReactNode } from 'react'

import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { styles } from '@/core/global_theme/styles'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import type { Voucher, VoucherStatus } from '@/vouchers/service/voucherService'

export interface VoucherTableProps {
  vouchers: Voucher[]
  planName: (planId: number) => string
  isLoading: boolean
  busyId: number | null
  onView: (voucher: Voucher) => void
  onVoid: (voucher: Voucher) => void
  onPrint: (voucher: Voucher) => void
  onGenerate: () => void
  title?: ReactNode
  actions?: ReactNode
  notice?: ReactNode
}

function statusTone(status: VoucherStatus): StatusTone {
  switch (status) {
    case 'IN_USE':
      return 'inuse'
    case 'UNUSED':
      return 'active'
    case 'LOCKED':
      return 'pending'
    case 'USED':
      return 'inactive'
    case 'VOID':
    case 'EXPIRED':
      return 'danger'
  }
}

function statusLabel(status: VoucherStatus): string {
  return status === 'IN_USE' ? 'IN USE' : status
}

function isVoidable(status: VoucherStatus): boolean {
  return status === 'UNUSED' || status === 'LOCKED'
}

function formatDate(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString()
}

export function VoucherTable({
  vouchers,
  planName,
  isLoading,
  busyId,
  onView,
  onVoid,
  onPrint,
  onGenerate,
  title,
  actions,
  notice,
}: VoucherTableProps) {
  const columns: TableColumn<Voucher>[] = [
    {
      key: 'code',
      header: 'Voucher Code',
      render: (voucher) => (
        <span className="font-mono text-[13px] font-semibold tracking-[0.06em] text-[var(--main-dark)]">
          {voucher.formatted_code}
        </span>
      ),
    },
    {
      key: 'secret',
      header: 'Switch Secret',
      render: (voucher) => (
        <span className="font-mono text-[12px] font-semibold tracking-[0.12em] text-[var(--main-dark)]">
          {voucher.switch_secret ?? '—'}
        </span>
      ),
    },
    {
      key: 'batch',
      header: 'Batch Name',
      render: (voucher) =>
        voucher.batch_name ? (
          <span className={styles.table.cellActive}>{voucher.batch_name}</span>
        ) : (
          <span className={styles.table.cellMuted}>—</span>
        ),
    },
    {
      key: 'plan',
      header: 'Target Plan',
      render: (voucher) => (
        <span className={styles.table.cellActive}>
          {planName(voucher.plan_id)}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (voucher) => (
        <StatusBadge
          label={statusLabel(voucher.status)}
          tone={statusTone(voucher.status)}
        />
      ),
    },
    {
      key: 'created_at',
      header: 'Date Created',
      render: (voucher) => (
        <span className={styles.table.cellMuted}>
          {formatDate(voucher.created_at)}
        </span>
      ),
    },
    {
      key: 'used_at',
      header: 'Date Used',
      render: (voucher) => (
        <span className={styles.table.cellMuted}>
          {formatDate(voucher.used_at)}
        </span>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (voucher) => {
        const isBusy = busyId === voucher.id
        return (
          <TableActions>
            <ActionIconButton
              icon={Eye}
              tone="view"
              label={`View ${voucher.formatted_code}`}
              title="View voucher"
              onClick={() => onView(voucher)}
            />
            <ActionIconButton
              icon={Ban}
              tone="delete"
              label={`Void ${voucher.formatted_code}`}
              title="Void voucher"
              disabled={isBusy || !isVoidable(voucher.status)}
              onClick={() => onVoid(voucher)}
            />
            <ActionIconButton
              icon={Printer}
              tone="edit"
              label={`Print ${voucher.formatted_code}`}
              title="Print voucher"
              onClick={() => onPrint(voucher)}
            />
          </TableActions>
        )
      },
    },
  ]

  return (
    <Table
      columns={columns}
      rows={vouchers}
      getRowKey={(voucher) => voucher.id}
      isLoading={isLoading}
      loadingRows={4}
      limit={10}
      rowClassName="transition hover:bg-[var(--bg-soft)]"
      tableClassName="min-w-[1000px]"
      title={title}
      actions={actions}
      notice={notice}
      emptyState={
        <div className="mx-auto grid max-w-sm place-items-center text-center">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-[var(--bg-soft)] text-[var(--muted)]">
            <Ticket className="h-6 w-6" aria-hidden="true" />
          </span>
          <p className="m-0 mt-4 font-semibold text-[var(--main-dark)]">
            No vouchers yet
          </p>
          <p className="m-0 mt-1 text-sm text-[var(--muted)]">
            Generate a batch from an active plan to start selling access.
          </p>
          <button
            type="button"
            onClick={onGenerate}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Generate Batch
          </button>
        </div>
      }
    />
  )
}
