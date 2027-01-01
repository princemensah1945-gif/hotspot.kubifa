/**
 * Create / edit / view modal for a hotspot template.
 *
 * The content editor is Monaco, so this modal is wide; it stays inside the
 * viewport with an internal scroll area.
 */

import { Loader2, X } from 'lucide-react'
import { useEffect, useState } from 'react'

import { TemplateEditorPane } from '@/templates/component/TemplateEditorPane'
import type { Template } from '@/templates/service/templateService'
import { styles } from '@/core/global_theme/styles'

export interface TemplateFormValues {
  name: string
  filename: string
  content: string
}

interface TemplateFormModalProps {
  open: boolean
  /** null => create. */
  template: Template | null
  readOnly?: boolean
  isSaving: boolean
  error: string | null
  portalBaseUrl: string
  onClose: () => void
  onSubmit: (values: TemplateFormValues) => void
}

export function TemplateFormModal({
  open,
  template,
  readOnly = false,
  isSaving,
  error,
  portalBaseUrl,
  onClose,
  onSubmit,
}: TemplateFormModalProps) {
  const [name, setName] = useState('')
  const [filename, setFilename] = useState('')
  const [content, setContent] = useState('')

  useEffect(() => {
    if (!open) return
    setName(template?.name ?? '')
    setFilename(template?.filename ?? '')
    setContent(template?.content ?? '')
  }, [open, template])

  if (!open) return null

  const isEditing = template !== null
  const title = readOnly
    ? 'View Template'
    : isEditing
      ? 'Edit Template'
      : 'New Template'

  return (
    <div className={styles.modal.overlay} role="dialog" aria-modal="true">
      <div className="max-h-[92vh] w-full max-w-[1200px] overflow-y-auto rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] p-5 shadow-panel md:p-7">
        <div className={styles.modal.header}>
          <div>
            <h2 className={styles.modal.title}>{title}</h2>
            <p className={styles.modal.description}>
              {readOnly
                ? 'Read-only view of the stored template.'
                : 'Link back with {{PORTAL_BASE_URL}}/{{BRANCH_SLUG}}/{{PORTAL_KEY}}. All three are replaced on push: the env origin and the device branch portal identity.'}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSaving}
            aria-label="Close"
            className={styles.modal.close}
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        {error ? <p className={styles.modal.notice}>{error}</p> : null}

        <div className="mb-4 grid gap-3 md:grid-cols-2">
          <label className="grid gap-1.5">
            <span className={styles.form.label}>Name</span>
            <input
              type="text"
              value={name}
              onChange={(event) => setName(event.target.value)}
              readOnly={readOnly}
              disabled={isSaving}
              className={styles.form.input}
              placeholder="Login page"
            />
          </label>
          <label className="grid gap-1.5">
            <span className={styles.form.label}>File name</span>
            <input
              type="text"
              value={filename}
              onChange={(event) => setFilename(event.target.value)}
              readOnly={readOnly || isEditing}
              disabled={isSaving || isEditing}
              className={`${styles.form.input} font-mono`}
              placeholder="login.html"
            />
          </label>
        </div>

        <TemplateEditorPane
          filename={filename}
          value={content}
          onChange={readOnly ? undefined : setContent}
          readOnly={readOnly}
          portalBaseUrl={portalBaseUrl}
        />

        <div className="mt-5 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={isSaving}
            className={styles.button.secondary}
          >
            {readOnly ? 'Close' : 'Cancel'}
          </button>
          {readOnly ? null : (
            <button
              type="button"
              onClick={() => onSubmit({ name, filename, content })}
              disabled={isSaving || !name.trim() || !filename.trim()}
              className={styles.button.primarySmall}
            >
              <span className="inline-flex items-center gap-2">
                {isSaving ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : null}
                {isEditing ? 'Save changes' : 'Create template'}
              </span>
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
