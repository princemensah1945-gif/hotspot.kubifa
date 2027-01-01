import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useCallback, useState } from 'react'

import { BranchFormModal } from '@/branches/component/BranchFormModal'
import { BranchConfirmModel } from '@/branches/component/BranchConfirmModel'
import { BranchStats } from '@/branches/component/BranchStats'
import { BranchTable } from '@/branches/component/BranchTable'
import { BranchTableMenu } from '@/branches/component/BranchTableMenu'
import { useBranches } from '@/branches/hook/useBranches'
import {
  branchErrorMessage,
  branchService,
  type Branch,
  type BranchInput,
} from '@/branches/service/branchService'
import { styles } from '@/core/global_theme/styles'

export function BranchesPage() {
  const {
    branches,
    summary,
    total,
    page,
    pageSize,
    isLoading,
    error,
    search,
    statusFilter,
    setSearch,
    setStatusFilter,
    setPage,
    refresh,
  } = useBranches()

  const [isModalOpen, setIsModalOpen] = useState(false)
  const [editing, setEditing] = useState<Branch | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [portalNotice, setPortalNotice] = useState<string | null>(null)
  const [confirming, setConfirming] = useState<{
    branch: Branch
    action: 'delete' | 'toggle'
  } | null>(null)
  const [confirmError, setConfirmError] = useState<string | null>(null)

  const openCreate = useCallback(() => {
    setEditing(null)
    setSaveError(null)
    setIsModalOpen(true)
  }, [])

  const openEdit = useCallback((branch: Branch) => {
    setEditing(branch)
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
    async (input: BranchInput) => {
      setIsSaving(true)
      setSaveError(null)
      try {
        if (editing) {
          await branchService.update(editing.id, input)
        } else {
          await branchService.create(input)
        }
        setIsModalOpen(false)
        setEditing(null)
        refresh()
      } catch (caught: unknown) {
        setSaveError(branchErrorMessage(caught))
      } finally {
        setIsSaving(false)
      }
    },
    [editing, refresh],
  )

  const openConfirm = useCallback((branch: Branch, action: 'delete' | 'toggle') => {
    setConfirmError(null)
    setConfirming({ branch, action })
  }, [])

  const closeConfirm = useCallback(() => {
    if (busyId !== null) return
    setConfirming(null)
    setConfirmError(null)
  }, [busyId])

  const handleCopyPortal = useCallback(async (branch: Branch) => {
    const url =
      branch.portal_url ||
      `${window.location.origin}/${branch.branch_slug}/${branch.portal_key}`
    setPortalNotice(null)
    setActionError(null)
    try {
      await navigator.clipboard.writeText(url)
      setPortalNotice(`Copied portal URL: ${url}`)
    } catch {
      setActionError(`Could not copy automatically: ${url}`)
    }
  }, [])

  const handleRegeneratePortal = useCallback(
    async (branch: Branch) => {
      setBusyId(branch.id)
      setActionError(null)
      setPortalNotice(null)
      try {
        const updated = await branchService.regeneratePortalKey(branch.id)
        setPortalNotice(
          `New portal URL for ${updated.name}: ${updated.portal_url}`,
        )
        refresh()
      } catch (caught: unknown) {
        setActionError(branchErrorMessage(caught))
      } finally {
        setBusyId(null)
      }
    },
    [refresh],
  )

  const handleConfirm = useCallback(async () => {
    if (!confirming) return
    const { branch, action } = confirming

    setBusyId(branch.id)
    setConfirmError(null)
    setActionError(null)
    try {
      if (action === 'delete') {
        await branchService.remove(branch.id)
      } else {
        await branchService.update(branch.id, { is_active: !branch.is_active })
      }
      setConfirming(null)
      refresh()
    } catch (caught: unknown) {
      setConfirmError(branchErrorMessage(caught))
    } finally {
      setBusyId(null)
    }
  }, [confirming, refresh])

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1
  const end = Math.min(page * pageSize, total)

  const isDeleteConfirm = confirming?.action === 'delete'
  const isDisableConfirm =
    confirming?.action === 'toggle' && confirming.branch.is_active
  const confirmTitle = isDeleteConfirm
    ? 'Delete branch?'
    : isDisableConfirm
      ? 'Disable branch?'
      : 'Enable branch?'
  const confirmDescription = isDeleteConfirm
    ? `"${confirming?.branch.name ?? ''}" will be permanently removed. Branches that still have plans or vouchers cannot be deleted.`
    : isDisableConfirm
      ? `New plans and vouchers cannot be created for "${confirming?.branch.name ?? ''}" while it is inactive.`
      : `"${confirming?.branch.name ?? ''}" will accept new plans and vouchers again.`
  const confirmLabel = isDeleteConfirm
    ? 'Delete branch'
    : isDisableConfirm
      ? 'Disable branch'
      : 'Enable branch'

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>
          Branch Management
        </h1>
        <p className={`m-0 ${styles.text.h5}`}>
          Business locations · {summary.total} registered
        </p>
      </header>

      <BranchStats summary={summary} branches={branches} />

      <section className="rounded-2xl bg-[var(--bg-main)] shadow-sm">
        <BranchTable
          branches={branches}
          isLoading={isLoading}
          busyId={busyId}
          onEdit={openEdit}
          onCopyPortal={(branch) => void handleCopyPortal(branch)}
          onRegeneratePortal={(branch) => void handleRegeneratePortal(branch)}
          onToggle={(branch) => openConfirm(branch, 'toggle')}
          onDelete={(branch) => openConfirm(branch, 'delete')}
          onAdd={openCreate}
          title="Branch Registry"
          actions={
            <BranchTableMenu
              search={search}
              onSearchChange={setSearch}
              statusFilter={statusFilter}
              onStatusFilterChange={setStatusFilter}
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
              {portalNotice ? (
                <p
                  role="status"
                  className="m-0 border-b border-[color-mix(in_srgb,var(--accent)_30%,transparent)] bg-[color-mix(in_srgb,var(--accent)_8%,white)] px-5 py-3 text-sm text-[var(--main-dark)]"
                >
                  {portalNotice}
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

      <BranchFormModal
        open={isModalOpen}
        branch={editing}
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
