import type { ReactNode } from 'react'

import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import type { Voucher, VoucherStatus } from '@/vouchers/service/voucherService'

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

function formatDate(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString()
}

function Detail({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="grid gap-1">
      <span className={styles.form.label}>{label}</span>
      <span className={styles.form.input}>{value}</span>
    </div>
  )
}

interface VoucherViewModalProps {
  open: boolean
  voucher: Voucher | null
  planName: (planId: number) => string
  isRegeneratingSecret?: boolean
  secretError?: string | null
  onRegenerateSecret?: (voucher: Voucher) => void
  onClose: () => void
}

export function VoucherViewModal({
  open,
  voucher,
  planName,
  isRegeneratingSecret = false,
  secretError = null,
  onRegenerateSecret,
  onClose,
}: VoucherViewModalProps) {
  return (
    <ModelBase
      open={open && voucher !== null}
      title="Voucher Details"
      description={voucher ? voucher.formatted_code : undefined}
      titleId="voucher-view-title"
      onClose={onClose}
      panelClassName="md:max-w-xl"
    >
      {voucher ? (
        <div className="grid gap-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Detail
              label="Voucher Code"
              value={
                <span className={`${styles.modal.title} !text-[14px]`}>
                  {voucher.formatted_code}
                </span>
              }
            />
            <Detail
              label="Status"
              value={
                <StatusBadge
                  label={statusLabel(voucher.status)}
                  tone={statusTone(voucher.status)}
                />
              }
            />
            <Detail label="Batch Name" value={voucher.batch_name ?? '—'} />
            <Detail label="Target Plan" value={planName(voucher.plan_id)} />
            <Detail
              label="RADIUS Username"
              value={
                <span className="font-mono tracking-[0.06em]">
                  {voucher.hidden_username}
                </span>
              }
            />
            <Detail
              label="Switch Secret"
              value={
                <span className="font-mono tracking-[0.14em]">
                  {voucher.switch_secret ?? '—'}
                </span>
              }
            />
            <Detail
              label="Switch Secret Updated"
              value={formatDate(voucher.switch_secret_regenerated_at)}
            />
            <Detail label="MAC Address" value={voucher.mac_address ?? '—'} />
            <Detail label="Date Created" value={formatDate(voucher.created_at)} />
            <Detail label="Date Used" value={formatDate(voucher.used_at)} />
            <Detail label="Expires" value={formatDate(voucher.expires_at)} />
            <Detail label="Voided" value={formatDate(voucher.voided_at)} />
          </div>

          {secretError ? (
            <p role="alert" className={styles.form.notice}>
              {secretError}
            </p>
          ) : null}

          <div className="mt-2 flex justify-between gap-2">
            {onRegenerateSecret ? (
              <button
                type="button"
                disabled={isRegeneratingSecret}
                onClick={() => onRegenerateSecret(voucher)}
                className={styles.button.secondary}
              >
                {isRegeneratingSecret
                  ? 'Regenerating…'
                  : 'Regenerate Switch Secret'}
              </button>
            ) : null}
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
