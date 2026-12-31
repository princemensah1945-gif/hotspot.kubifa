/** Voucher redemption attempts: successes, re-entries and failures. */

import { Table, type TableColumn } from '@/core/ui/table'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { styles } from '@/core/global_theme/styles'
import {
  formatDateTime,
  formatGhs,
  type VoucherResult,
  type VoucherTransaction,
} from '@/finance/service/financeService'

const RESULT_TONES: Record<VoucherResult, StatusTone> = {
  SUCCESS: 'active',
  FAILED: 'danger',
  ALREADY_ACTIVE: 'unknown',
  SWITCHED: 'pending',
}

const RESULT_LABELS: Record<VoucherResult, string> = {
  SUCCESS: 'Success',
  FAILED: 'Failed',
  ALREADY_ACTIVE: 'Already active',
  SWITCHED: 'Switched',
}

function channelLabel(channel: VoucherTransaction['channel']): string {
  return channel === 'ONLINE' ? 'Online' : 'Code / Walk-in'
}

export interface VoucherActivityTableProps {
  items: VoucherTransaction[]
  isLoading: boolean
  title?: string
}

export function VoucherActivityTable({
  items,
  isLoading,
  title = 'Voucher Activity',
}: VoucherActivityTableProps) {
  const columns: TableColumn<VoucherTransaction>[] = [
    {
      key: 'time',
      header: 'Time',
      render: (item) => (
        <span className={styles.table.cellActive}>
          {formatDateTime(item.occurred_at)}
        </span>
      ),
    },
    {
      key: 'code',
      header: 'Voucher',
      render: (item) => (
        <p className={`m-0 font-mono font-semibold text-[var(--main-dark)]`}>
          {item.code}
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
      key: 'mac',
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
      key: 'channel',
      header: 'Channel',
      render: (item) => (
        <span className={styles.table.cellMuted}>{channelLabel(item.channel)}</span>
      ),
    },
    {
      key: 'result',
      header: 'Result',
      render: (item) => (
        <div className="flex flex-col items-start gap-1">
          <StatusBadge
            label={RESULT_LABELS[item.result] ?? item.result}
            tone={RESULT_TONES[item.result] ?? 'unknown'}
          />
          {item.failure_reason ? (
            <span className={`${styles.table.cellMuted} font-mono`}>
              {item.failure_reason}
            </span>
          ) : null}
        </div>
      ),
    },
  ]

  return (
    <Table
      columns={columns}
      rows={items}
      getRowKey={(item) => item.id}
      isLoading={isLoading}
      title={title}
      emptyState={
        <p className={`m-0 text-center ${styles.table.cellMuted}`}>
          No voucher activity in this period.
        </p>
      }
    />
  )
}
