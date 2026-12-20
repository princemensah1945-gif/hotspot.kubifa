/**
 * Hotspot Templates list page (`/templates`).
 *
 * Default templates are seeded on first boot and cannot be deleted; custom
 * templates can be created, edited and deleted. Every row can be pushed to one
 * or more ACTIVE routers (PORTAL_BASE_URL is injected server-side).
 */

import { Loader2 } from 'lucide-react'
import { useCallback, useMemo, useState } from 'react'

import { ApplyDevicesModal } from '@/core/component/ApplyDevicesModal'
import { styles } from '@/core/global_theme/styles'
import { TemplateTable } from '@/templates/component/TemplateTable'
import { TemplateTableMenu } from '@/templates/component/TemplateTableMenu'
import { useTemplates } from '@/templates/hook/useTemplates'
import {
  TemplateFormModal,
  type TemplateFormValues,
} from '@/templates/component/TemplateFormModal'
import {
  templateErrorMessage,
  templateService,
  type Template,
} from '@/templates/service/templateService'

type FormMode = { template: Template | null; readOnly: boolean }

const PREVIEW_PORTAL_URL =
  typeof window === 'undefined' ? 'http://localhost:8000' : window.location.origin

export function TemplatesPage() {
  const { templates, isLoading, error, refresh } = useTemplates()

  const [form, setForm] = useState<FormMode | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)

  const [applying, setApplying] = useState<Template | null>(null)
  const [isApplying, setIsApplying] = useState(false)
  const [applyError, setApplyError] = useState<string | null>(null)

  const [deleting, setDeleting] = useState<Template | null>(null)
  const [isDeleting, setIsDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const [banner, setBanner] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [search, setSearch] = useState('')

  const filteredTemplates = useMemo(() => {
    const query = search.trim().toLowerCase()
    if (!query) return templates
    return templates.filter(
      (template) =>
        template.name.toLowerCase().includes(query) ||
        template.filename.toLowerCase().includes(query),
    )
  }, [search, templates])

  const openCreate = useCallback(() => {
    setSaveError(null)
    setForm({ template: null, readOnly: false })
  }, [])

  const openEdit = useCallback((template: Template) => {
    setSaveError(null)
    setForm({ template, readOnly: false })
  }, [])

  const openView = useCallback((template: Template) => {
    setSaveError(null)
    setForm({ template, readOnly: true })
  }, [])

  const closeForm = useCallback(() => {
    if (isSaving) return
    setForm(null)
    setSaveError(null)
  }, [isSaving])

  const handleSubmit = useCallback(
    async (values: TemplateFormValues) => {
      if (!form) return
      setIsSaving(true)
      setSaveError(null)
      try {
        if (form.template) {
          await templateService.update(form.template.id, {
            name: values.name,
            content: values.content,
          })
          setBanner(`Saved "${values.name}".`)
        } else {
          await templateService.create({
            name: values.name,
            filename: values.filename,
            content: values.content,
          })
          setBanner(`Created "${values.name}".`)
        }
        setForm(null)
        refresh()
      } catch (caught: unknown) {
        setSaveError(templateErrorMessage(caught))
      } finally {
        setIsSaving(false)
      }
    },
    [form, refresh],
  )

  const handleApply = useCallback(
    async (deviceIds: number[]) => {
      if (!applying) return
      setIsApplying(true)
      setApplyError(null)
      setActionError(null)
      try {
        const result = await templateService.apply(applying.id, deviceIds)
        const failed = result.results.filter((item) => !item.ok)
        setBanner(
          failed.length === 0
            ? `Applied ${result.filename} to ${result.applied} device(s).`
            : `Applied to ${result.applied}/${result.results.length} device(s). ` +
                failed
                  .map((item) => `${item.host_ip}: ${item.error ?? 'failed'}`)
                  .join(' · '),
        )
        setApplying(null)
        refresh()
      } catch (caught: unknown) {
        setApplyError(templateErrorMessage(caught))
      } finally {
        setIsApplying(false)
      }
    },
    [applying, refresh],
  )

  const handleDelete = useCallback(async () => {
    if (!deleting) return
    setIsDeleting(true)
    setDeleteError(null)
    setActionError(null)
    try {
      await templateService.remove(deleting.id)
      setBanner(`Deleted "${deleting.name}".`)
      setDeleting(null)
      refresh()
    } catch (caught: unknown) {
      setDeleteError(templateErrorMessage(caught))
    } finally {
      setIsDeleting(false)
    }
  }, [deleting, refresh])

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>Hotspot Templates</h1>
        <p className={`m-0 ${styles.text.h5}`}>
          {templates.length} template(s) · {PORTAL_PLACEHOLDER_NOTE}
        </p>
      </header>

      <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
        <TemplateTable
          templates={filteredTemplates}
          isLoading={isLoading}
          busyId={deleting?.id ?? (isApplying ? applying?.id ?? null : null)}
          onView={openView}
          onEdit={openEdit}
          onApply={(template) => {
            setApplyError(null)
            setApplying(template)
          }}
          onDelete={(template) => {
            if (template.is_default) {
              setActionError('Default templates cannot be deleted (403).')
              return
            }
            setDeleteError(null)
            setDeleting(template)
          }}
          onAdd={openCreate}
          title="Template Registry"
          actions={
            <TemplateTableMenu
              search={search}
              onSearchChange={setSearch}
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
              {banner ? (
                <p
                  role="status"
                  className="m-0 border-b border-[color-mix(in_srgb,var(--success)_30%,transparent)] bg-[color-mix(in_srgb,var(--success)_8%,white)] px-5 py-3 text-sm text-[color-mix(in_srgb,var(--success)_75%,black)]"
                >
                  {banner}
                </p>
              ) : null}
            </>
          }
        />
      </section>

      <TemplateFormModal
        open={form !== null}
        template={form?.template ?? null}
        readOnly={form?.readOnly ?? false}
        isSaving={isSaving}
        error={saveError}
        portalBaseUrl={PREVIEW_PORTAL_URL}
        onClose={closeForm}
        onSubmit={(values) => void handleSubmit(values)}
      />

      <ApplyDevicesModal
        open={applying !== null}
        title={`Apply ${applying?.filename ?? 'template'}`}
        description="PORTAL_BASE_URL is injected server-side, then the file is pushed over FTP/SFTP."
        confirmLabel="Apply"
        isBusy={isApplying}
        error={applyError}
        onClose={() => {
          if (!isApplying) setApplying(null)
        }}
        onApply={(deviceIds) => void handleApply(deviceIds)}
      />

      {deleting ? (
        <div className={styles.modal.overlay} role="dialog" aria-modal="true">
          <div className={styles.modal.panel}>
            <div className={styles.modal.header}>
              <div>
                <h2 className={styles.modal.title}>Delete template?</h2>
                <p className={styles.modal.description}>
                  "{deleting.name}" will be removed from the catalogue. Files
                  already pushed to a router are not touched.
                </p>
              </div>
            </div>
            {deleteError ? <p className={styles.modal.notice}>{deleteError}</p> : null}
            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setDeleting(null)}
                disabled={isDeleting}
                className={styles.button.secondary}
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void handleDelete()}
                disabled={isDeleting}
                className={styles.button.danger}
              >
                <span className="inline-flex items-center gap-2">
                  {isDeleting ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : null}
                  Delete template
                </span>
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}

const PORTAL_PLACEHOLDER_NOTE =
  '{{PORTAL_BASE_URL}}/b/{{BRANCH_ID}} injected on push'
