import type { ReactNode } from 'react'

import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import {
  formatDateTime,
  formatGhs,
  type FinanceTransaction,
  type TransactionStatus,
} from '@/finance/service/financeService'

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

function Detail({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="grid gap-1">
      <span className={styles.text.hint}>{label}</span>
      <span className="text-sm font-medium text-[var(--main-dark)]">{value}</span>
    </div>
  )
}

interface TransactionViewModalProps {
  open: boolean
  transaction: FinanceTransaction | null
  planName: (planId: number | null) => string
  onClose: () => void
}

export function TransactionViewModal({
  open,
  transaction,
  planName,
  onClose,
}: TransactionViewModalProps) {
  return (
    <ModelBase
      open={open && transaction !== null}
      title="Transaction Details"
      description={transaction ? transaction.express_pay_ref : undefined}
      titleId="finance-transaction-title"
      onClose={onClose}
      panelClassName="md:max-w-xl"
    >
      {transaction ? (
        <div className="grid gap-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Detail
              label="Reference"
              value={
                <span className="font-mono tracking-[0.04em]">
                  {transaction.express_pay_ref}
                </span>
              }
            />
            <Detail
              label="Status"
              value={
                <StatusBadge
                  label={transaction.status}
                  tone={statusTone(transaction.status)}
                />
              }
            />
            <Detail label="Amount" value={formatGhs(transaction.amount_ghs)} />
            <Detail label="Currency" value={transaction.currency} />
            <Detail
              label="Target Plan"
              value={planName(transaction.plan_id)}
            />
            <Detail
              label="MAC Address"
              value={
                transaction.mac_address ? (
                  <span className="font-mono">{transaction.mac_address}</span>
                ) : (
                  '—'
                )
              }
            />
            <Detail label="Phone" value={transaction.phone ?? '—'} />
            <Detail
              label="Created"
              value={formatDateTime(transaction.created_at)}
            />
            <Detail label="Paid" value={formatDateTime(transaction.paid_at)} />
            <Detail
              label="Voucher Fulfillment"
              value={
                <StatusBadge
                  label={transaction.fulfillment_status}
                  tone={
                    transaction.fulfillment_status === 'DONE'
                      ? 'active'
                      : transaction.fulfillment_status === 'FAILED'
                        ? 'danger'
                        : 'pending'
                  }
                />
              }
            />
            <Detail
              label="Voucher ID"
              value={transaction.voucher_id ?? '—'}
            />
            <Detail
              label="Fulfilled"
              value={formatDateTime(transaction.fulfilled_at)}
            />
            <Detail
              label="Fulfillment Attempts"
              value={transaction.fulfillment_attempts}
            />
            {transaction.last_fulfillment_error ? (
              <Detail
                label="Fulfillment Error"
                value={transaction.last_fulfillment_error}
              />
            ) : null}
          </div>

          <div className="mt-2 flex justify-end">
            <button
              type="button"
              onClick={onClose}
              className={styles.button.secondary}
            >
              Close
            </button>
          </div>
        </div>
      ) : null}
    </ModelBase>
  )
}
