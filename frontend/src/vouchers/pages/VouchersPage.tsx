import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useCallback, useState } from 'react'

import { BranchConfirmModel } from '@/branches/component/BranchConfirmModel'
import { styles } from '@/core/global_theme/styles'
import {
  voucherErrorMessage,
  voucherService,
  type GenerateBatchInput,
  type Voucher,
  type VoucherStatus,
} from '@/vouchers/service/voucherService'
import { VoucherFormModal } from '@/vouchers/component/VoucherFormModal'
import { VoucherStats } from '@/vouchers/component/VoucherStats'
import { VoucherTable } from '@/vouchers/component/VoucherTable'
import { VoucherTableMenu } from '@/vouchers/component/VoucherTableMenu'
import { VoucherViewModal } from '@/vouchers/component/VoucherViewModal'
import { useVoucherPlans } from '@/vouchers/hook/useVoucherPlans'
import { useVouchers } from '@/vouchers/hook/useVouchers'

function escapeHtml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

export function VouchersPage() {
  const [planFilter, setPlanFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [search, setSearch] = useState('')

  const { vouchers, summary, total, page, pageSize, isLoading, error, setPage, refresh } =
    useVouchers({
      planId: planFilter ? Number(planFilter) : undefined,
      status: statusFilter ? (statusFilter as VoucherStatus) : undefined,
      search,
    })
  const { plans } = useVoucherPlans()

  const [isGenerateOpen, setIsGenerateOpen] = useState(false)
  const [isGenerating, setIsGenerating] = useState(false)
  const [generateError, setGenerateError] = useState<string | null>(null)
  const [viewing, setViewing] = useState<Voucher | null>(null)
  const [voiding, setVoiding] = useState<Voucher | null>(null)
  const [isVoiding, setIsVoiding] = useState(false)
  const [voidError, setVoidError] = useState<string | null>(null)
  const [isRegeneratingSecret, setIsRegeneratingSecret] = useState(false)
  const [secretError, setSecretError] = useState<string | null>(null)

  const planNames = new Map(plans.map((plan) => [plan.id, plan.name]))
  const planName = (planId: number) => planNames.get(planId) ?? `Plan #${planId}`
  const activePlans = plans.filter((plan) => plan.is_active)

  const openGenerate = useCallback(() => {
    setGenerateError(null)
    setIsGenerateOpen(true)
  }, [])

  const closeGenerate = useCallback(() => {
    if (isGenerating) return
    setIsGenerateOpen(false)
    setGenerateError(null)
  }, [isGenerating])

  const handleGenerate = useCallback(
    async (input: GenerateBatchInput) => {
      setIsGenerating(true)
      setGenerateError(null)
      try {
        await voucherService.generate(input)
        setIsGenerateOpen(false)
        refresh()
      } catch (caught: unknown) {
        setGenerateError(voucherErrorMessage(caught))
      } finally {
        setIsGenerating(false)
      }
    },
    [refresh],
  )

  const openVoid = useCallback((voucher: Voucher) => {
    setVoidError(null)
    setVoiding(voucher)
  }, [])

  const closeVoid = useCallback(() => {
    if (isVoiding) return
    setVoiding(null)
    setVoidError(null)
  }, [isVoiding])

  const handleVoid = useCallback(async () => {
    if (!voiding) return
    setIsVoiding(true)
    setVoidError(null)
    try {
      await voucherService.void(voiding.id)
      setVoiding(null)
      refresh()
    } catch (caught: unknown) {
      setVoidError(voucherErrorMessage(caught))
    } finally {
      setIsVoiding(false)
    }
  }, [refresh, voiding])

  const handleRegenerateSecret = useCallback(
    async (voucher: Voucher) => {
      setIsRegeneratingSecret(true)
      setSecretError(null)
      try {
        const updated = await voucherService.regenerateSwitchSecret(voucher.id)
        setViewing(updated)
        refresh()
      } catch (caught: unknown) {
        setSecretError(voucherErrorMessage(caught))
      } finally {
        setIsRegeneratingSecret(false)
      }
    },
    [refresh],
  )

  const printVoucher = useCallback(
    (voucher: Voucher) => {
      const planLabel = planName(voucher.plan_id)
      const win = window.open('', '_blank', 'width=420,height=640')
      if (!win) return
      win.document.write(`<!doctype html>
<html>
  <head>
    <title>${escapeHtml(voucher.formatted_code)}</title>
    <style>
      body { font-family: system-ui, sans-serif; padding: 32px; text-align: center; }
      .code { font-family: ui-monospace, monospace; font-size: 22px; font-weight: 700; letter-spacing: 0.12em; margin: 24px 0; }
      .muted { color: #64748b; font-size: 13px; }
    </style>
  </head>
  <body>
    <p class="muted">WiFi Access Voucher</p>
    <p class="code">${escapeHtml(voucher.formatted_code)}</p>
    <p>Switch Secret: <strong>${escapeHtml(voucher.switch_secret ?? '—')}</strong></p>
    <p>${escapeHtml(planLabel)}</p>
    <p class="muted">${escapeHtml(voucher.status === 'IN_USE' ? 'IN USE' : voucher.status)}</p>
  </body>
</html>`)
      win.document.close()
      win.focus()
      win.print()
    },
    [planName],
  )

  const exportCsv = useCallback(() => {
    voucherService.exportCsv({
      planId: planFilter ? Number(planFilter) : undefined,
      status: statusFilter ? (statusFilter as VoucherStatus) : undefined,
      search,
    })
  }, [planFilter, statusFilter, search])

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1
  const end = Math.min(page * pageSize, total)

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>Voucher Management</h1>
        <p className={`m-0 ${styles.text.h5}`}>
          Access codes · {total} in view
        </p>
      </header>

      <VoucherStats summary={summary} />

      <section className="rounded-2xl bg-[var(--bg-main)] shadow-sm">
        <VoucherTable
          vouchers={vouchers}
          planName={planName}
          isLoading={isLoading}
          busyId={isVoiding ? (voiding?.id ?? null) : null}
          onView={setViewing}
          onVoid={openVoid}
          onPrint={printVoucher}
          onGenerate={openGenerate}
          title="Voucher Registry"
          actions={
            <VoucherTableMenu
              search={search}
              onSearchChange={setSearch}
              plans={plans}
              planFilter={planFilter}
              onPlanFilterChange={setPlanFilter}
              statusFilter={statusFilter}
              onStatusFilterChange={setStatusFilter}
              onGenerate={openGenerate}
              onExport={exportCsv}
            />
          }
          notice={
            error ? (
              <p
                role="alert"
                className="m-0 border-b border-[color-mix(in_srgb,var(--danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,white)] px-5 py-3 text-sm text-[var(--danger)]"
              >
                {error}
              </p>
            ) : null
          }
        />

        <div className="flex flex-col items-center gap-3 border-t border-[var(--text)] px-5 py-4 text-[var(--muted)] sm:flex-row sm:items-center sm:justify-between">
          <p className={`m-0 ${styles.table.Showing}`}>
            Showing {start} to {end} of {total} entries
          </p>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPage(page - 1)}
              disabled={page <= 1 || isLoading}
              aria-label="Previous page"
              className={styles.table.nextforPrev}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </button>
            <span className={styles.table.Showing}>
              Page {page} of {totalPages}
            </span>
            <button
              type="button"
              onClick={() => setPage(page + 1)}
              disabled={page >= totalPages || isLoading}
              aria-label="Next page"
              className={styles.table.nextforPrev}
            >
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </section>

      <VoucherFormModal
        open={isGenerateOpen}
        plans={activePlans}
        isGenerating={isGenerating}
        error={generateError}
        onClose={closeGenerate}
        onSubmit={(input) => void handleGenerate(input)}
      />

      <VoucherViewModal
        open={viewing !== null}
        voucher={viewing}
        planName={planName}
        isRegeneratingSecret={isRegeneratingSecret}
        secretError={secretError}
        onRegenerateSecret={(voucher) => void handleRegenerateSecret(voucher)}
        onClose={() => {
          setViewing(null)
          setSecretError(null)
        }}
      />

      <BranchConfirmModel
        open={voiding !== null}
        title="Void voucher?"
        description={
          voiding
            ? `"${voiding.formatted_code}" will stop working immediately. This cannot be undone.`
            : ''
        }
        confirmLabel="Void voucher"
        tone="danger"
        isBusy={isVoiding}
        error={voidError}
        onClose={closeVoid}
        onConfirm={() => void handleVoid()}
      />
    </div>
  )
}
