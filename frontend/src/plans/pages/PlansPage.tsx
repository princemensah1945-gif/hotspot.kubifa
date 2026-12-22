import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useCallback, useState } from 'react'

import { BranchConfirmModel } from '@/branches/component/BranchConfirmModel'
import { styles } from '@/core/global_theme/styles'
import { PlanFormModal } from '@/plans/component/PlanFormModal'
import { PlanStats } from '@/plans/component/PlanStats'
import { PlanTable } from '@/plans/component/PlanTable'
import { PlanTableMenu } from '@/plans/component/PlanTableMenu'
import { usePlanBranches } from '@/plans/hook/usePlanBranches'
import { usePlans } from '@/plans/hook/usePlans'
import {
  planErrorMessage,
  planService,
  type Plan,
  type PlanInput,
} from '@/plans/service/planService'

export function PlansPage() {
  const { plans, summary, total, page, pageSize, isLoading, error, setPage, refresh } =
    usePlans()
  const { branches } = usePlanBranches()

  const [isModalOpen, setIsModalOpen] = useState(false)
  const [editing, setEditing] = useState<Plan | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [confirming, setConfirming] = useState<{
    plan: Plan
    action: 'delete' | 'toggle'
  } | null>(null)
  const [confirmError, setConfirmError] = useState<string | null>(null)

  const branchNames = new Map(branches.map((branch) => [branch.id, branch.name]))
  const branchName = (branchId: number) =>
    branchNames.get(branchId) ?? `Branch #${branchId}`

  const openCreate = useCallback(() => {
    setEditing(null)
    setSaveError(null)
    setIsModalOpen(true)
  }, [])

  const openEdit = useCallback((plan: Plan) => {
    setEditing(plan)
    setSaveError(null)
    setIsModalOpen(true)
  }, [])

  const closeModal = useCallback(() => {
    if (isSaving) return
    setIsModalOpen(false)
    setEditing(null)
    setSaveError(null)
  }, [isSaving])

  const handleSave = useCallback(
    async (input: PlanInput) => {
      setIsSaving(true)
      setSaveError(null)
      try {
        if (editing) {
          await planService.update(editing.id, {
            name: input.name,
            price_minor: input.price_minor,
            billing_cycle: input.billing_cycle,
            duration: input.duration,
            expiry_days: input.expiry_days,
            upload_speed_mbps: input.upload_speed_mbps,
            download_speed_mbps: input.download_speed_mbps,
            max_devices: input.max_devices,
            is_active: input.is_active,
            plan_type: input.plan_type,
            idle_timeout_minutes: input.idle_timeout_minutes,
            data_limit_gb: input.data_limit_gb,
            burst_enabled: input.burst_enabled,
            burst_multiplier: input.burst_multiplier,
            burst_upload_mbps: input.burst_upload_mbps,
            burst_download_mbps: input.burst_download_mbps,
            burst_threshold_upload_mbps: input.burst_threshold_upload_mbps,
            burst_threshold_download_mbps: input.burst_threshold_download_mbps,
            burst_time_seconds: input.burst_time_seconds,
            fup_enabled: input.fup_enabled,
            fup_trigger_gb: input.fup_trigger_gb,
            fup_reduced_upload_mbps: input.fup_reduced_upload_mbps,
            fup_reduced_download_mbps: input.fup_reduced_download_mbps,
          })
        } else {
          await planService.create(input)
        }
        setIsModalOpen(false)
        setEditing(null)
        refresh()
      } catch (caught: unknown) {
        setSaveError(planErrorMessage(caught))
      } finally {
        setIsSaving(false)
      }
    },
    [editing, refresh],
  )

  const openConfirm = useCallback((plan: Plan, action: 'delete' | 'toggle') => {
    setConfirmError(null)
    setConfirming({ plan, action })
  }, [])

  const closeConfirm = useCallback(() => {
    if (busyId !== null) return
    setConfirming(null)
    setConfirmError(null)
  }, [busyId])

  const handleConfirm = useCallback(async () => {
    if (!confirming) return
    const { plan, action } = confirming

    setBusyId(plan.id)
    setConfirmError(null)
    setActionError(null)
    try {
      if (action === 'delete') {
        await planService.remove(plan.id)
      } else {
        await planService.update(plan.id, { is_active: !plan.is_active })
      }
      setConfirming(null)
      refresh()
    } catch (caught: unknown) {
      setConfirmError(planErrorMessage(caught))
    } finally {
      setBusyId(null)
    }
  }, [confirming, refresh])

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1
  const end = Math.min(page * pageSize, total)

  const isDeleteConfirm = confirming?.action === 'delete'
  const isDisableConfirm = confirming?.action === 'toggle' && confirming.plan.is_active
  const confirmTitle = isDeleteConfirm
    ? 'Delete plan?'
    : isDisableConfirm
      ? 'Disable plan?'
      : 'Enable plan?'
  const confirmDescription = isDeleteConfirm
    ? `"${confirming?.plan.name ?? ''}" will be permanently removed. Plans that still have vouchers cannot be deleted.`
    : isDisableConfirm
      ? `New vouchers cannot use "${confirming?.plan.name ?? ''}" while it is disabled.`
      : `"${confirming?.plan.name ?? ''}" can be sold and used for new vouchers again.`
  const confirmLabel = isDeleteConfirm
    ? 'Delete plan'
    : isDisableConfirm
      ? 'Disable plan'
      : 'Enable plan'

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>Plan Management</h1>
        <p className={`m-0 ${styles.text.h5}`}>
          Commercial bundles · {total} defined
        </p>
      </header>

      <PlanStats summary={summary} activeBranches={branches.length} />

      <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
        <PlanTable
          plans={plans}
          branchName={branchName}
          isLoading={isLoading}
          busyId={busyId}
          onEdit={openEdit}
          onToggle={(plan) => openConfirm(plan, 'toggle')}
          onDelete={(plan) => openConfirm(plan, 'delete')}
          onAdd={openCreate}
          title="Plan Registry"
          actions={
            <PlanTableMenu
              onAdd={openCreate}
              onRefresh={refresh}
              isRefreshing={isLoading}
            />
          }
          notice={
            <>
              {error ? (
                <p
                  role="alert"
                  className="m-0 border-b border-[color-mix(in_srgb,var(--danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,white)] px-5 py-3 text-sm text-[var(--danger)]"
                >
                  {error}
                </p>
              ) : null}
              {actionError ? (
                <p
                  role="alert"
                  className="m-0 border-b border-[color-mix(in_srgb,var(--danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,white)] px-5 py-3 text-sm text-[var(--danger)]"
                >
                  {actionError}
                </p>
              ) : null}
            </>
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

      <PlanFormModal
        open={isModalOpen}
        plan={editing}
        branches={branches}
        branchName={branchName}
        isSaving={isSaving}
        error={saveError}
        onClose={closeModal}
        onSubmit={(input) => void handleSave(input)}
      />

      <BranchConfirmModel
        open={confirming !== null}
        title={confirmTitle}
        description={confirmDescription}
        confirmLabel={confirmLabel}
        tone={isDeleteConfirm || isDisableConfirm ? 'danger' : 'success'}
        isBusy={busyId !== null}
        error={confirmError}
        onClose={closeConfirm}
        onConfirm={() => void handleConfirm()}
      />
    </div>
  )
}
