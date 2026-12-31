/** Global ledger: ExpressPay payments and voucher attempts in one table. */

import type { ReactNode } from 'react'

import { Table, type TableColumn } from '@/core/ui/table'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { SourceBadge, pillClass } from '@/core/ui/source'
import { styles } from '@/core/global_theme/styles'
import {
  formatDateTime,
  formatGhs,
  type LedgerEntry,
  type LedgerStatus,
} from '@/finance/service/financeService'

const STATUS_TONES: Record<LedgerStatus, StatusTone> = {
  PENDING: 'pending',
  SUCCESS: 'active',
  FAILED: 'danger',
  ALREADY_ACTIVE: 'unknown',
  SWITCHED: 'pending',
}

const STATUS_LABELS: Record<LedgerStatus, string> = {
  PENDING: 'Pending',
  SUCCESS: 'Success',
  FAILED: 'Failed',
  ALREADY_ACTIVE: 'Already active',
  SWITCHED: 'Switched',
}

function detail(item: LedgerEntry): string {
  if (item.source === 'EXPRESSPAY') {
    return item.phone ? `MoMo · ${item.phone}` : 'MoMo'
  }
  const channel = item.channel === 'ONLINE' ? 'Online' : 'Code / Walk-in'
  return item.failure_reason ? `${channel} · ${item.failure_reason}` : channel
}

export interface LedgerTableProps {
  entries: LedgerEntry[]
  isLoading: boolean
  title?: string
  actions?: ReactNode
  notice?: ReactNode
}

export function LedgerTable({
  entries,
  isLoading,
  title = 'Global Ledger',
  actions,
  notice,
}: LedgerTableProps) {
  const columns: TableColumn<LedgerEntry>[] = [
    {
      key: 'time',
      header: 'Time',
      render: (item) => (
        <span className={styles.table.cellActive}>{formatDateTime(item.occurred_at)}</span>
      ),
    },
    {
      key: 'source',
      header: 'Source',
      render: (item) => <SourceBadge source={item.source} />,
    },
    {
      key: 'reference',
      header: 'Reference',
      render: (item) => (
        <p className="m-0 font-mono text-[12.5px] font-semibold text-[var(--main-dark)]">
          {item.reference}
        </p>
      ),
    },
    {
      key: 'plan',
      header: 'Plan',
      render: (item) => (
        <span className={styles.table.cellActive}>
          {item.plan_name ?? (item.plan_id ? `Plan #${item.plan_id}` : '—')}
        </span>
      ),
    },
    {
      key: 'branch',
      header: 'Branch',
      render: (item) => (
        <span className={styles.table.cellMuted}>{item.branch_name ?? '—'}</span>
      ),
    },
    {
      key: 'device',
      header: 'Device',
      render: (item) => (
        <span className={`${styles.table.cellMuted} font-mono`}>
          {item.mac_address ?? '—'}
        </span>
      ),
    },
    {
      key: 'amount',
      header: 'Amount',
      render: (item) => (
        <span className="font-mono text-sm font-semibold text-[var(--main-dark)]">
          {formatGhs(item.amount_ghs)}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (item) => {
        const label = STATUS_LABELS[item.status] ?? item.status
        if (item.status === 'SWITCHED') {
          // Exact VOUCHER pill geometry/typography with amber (pending) colors.
          return <span className={pillClass('voucher')}>{label}</span>
        }
        return (
          <StatusBadge
            label={label}
            tone={STATUS_TONES[item.status] ?? 'unknown'}
          />
        )
      },
    },
    {
      key: 'detail',
      header: 'Detail',
      render: (item) => (
        <span className={`${styles.table.cellMuted} font-mono`}>{detail(item)}</span>
      ),
    },
  ]

  return (
    <Table
      columns={columns}
      rows={entries}
      getRowKey={(item) => item.id}
      isLoading={isLoading}
      title={title}
      actions={actions}
      notice={notice}
      emptyState={
        <p className={`m-0 text-center ${styles.table.cellMuted}`}>
          No payments or voucher activity in this period.
        </p>
      }
    />
  )
}
