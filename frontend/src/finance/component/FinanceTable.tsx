import { Eye, Wallet } from 'lucide-react'
import type { ReactNode } from 'react'

import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { styles } from '@/core/global_theme/styles'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import {
  formatDateTime,
  formatGhs,
  type FinanceTransaction,
  type TransactionStatus,
} from '@/finance/service/financeService'

export interface FinanceTableProps {
  transactions: FinanceTransaction[]
  planName: (planId: number | null) => string
  isLoading: boolean
  onView: (transaction: FinanceTransaction) => void
  title?: ReactNode
  actions?: ReactNode
  notice?: ReactNode
}

function statusTone(status: TransactionStatus): StatusTone {
  switch (status) {
    case 'SUCCESS':
      return 'active'
    case 'PENDING':
      return 'pending'
    case 'FAILED':
      return 'danger'
  }
}

export function FinanceTable({
  transactions,
  planName,
  isLoading,
  onView,
  title,
  actions,
  notice,
}: FinanceTableProps) {
  const columns: TableColumn<FinanceTransaction>[] = [
    {
      key: 'reference',
      header: 'Reference',
      render: (transaction) => (
        <span className="font-mono text-[13px] font-semibold tracking-[0.04em] text-[var(--main-dark)]">
          {transaction.express_pay_ref}
        </span>
      ),
    },
    {
      key: 'amount',
      header: 'Amount',
      render: (transaction) => (
        <span className={styles.table.cellActive}>
          {formatGhs(transaction.amount_ghs)}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (transaction) => (
        <StatusBadge
          label={transaction.status}
          tone={statusTone(transaction.status)}
        />
      ),
    },
    {
      key: 'plan',
      header: 'Plan',
      render: (transaction) => (
        <span className={styles.table.cellActive}>
          {planName(transaction.plan_id)}
        </span>
      ),
    },
    {
      key: 'mac',
      header: 'MAC Address',
      render: (transaction) =>
        transaction.mac_address ? (
          <span className="font-mono text-[12px] text-[var(--main-dark)]">
            {transaction.mac_address}
          </span>
        ) : (
          <span className={styles.table.cellMuted}>—</span>
        ),
    },
    {
      key: 'created_at',
      header: 'Created',
      render: (transaction) => (
        <span className={styles.table.cellMuted}>
          {formatDateTime(transaction.created_at)}
        </span>
      ),
    },
    {
      key: 'paid_at',
      header: 'Paid',
      render: (transaction) => (
        <span className={styles.table.cellMuted}>
          {formatDateTime(transaction.paid_at)}
        </span>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (transaction) => (
        <TableActions>
          <ActionIconButton
            icon={Eye}
            tone="view"
            label={`View ${transaction.express_pay_ref}`}
            title="View transaction"
            onClick={() => onView(transaction)}
          />
        </TableActions>
      ),
    },
  ]

  return (
    <Table
      columns={columns}
      rows={transactions}
      getRowKey={(transaction) => transaction.id}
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
            <Wallet className="h-6 w-6" aria-hidden="true" />
          </span>
          <p className="m-0 mt-4 font-semibold text-[var(--main-dark)]">
            No transactions yet
          </p>
          <p className="m-0 mt-1 text-sm text-[var(--muted)]">
            ExpressPay payments appear here as soon as checkout is initiated.
          </p>
        </div>
      }
    />
  )
}
