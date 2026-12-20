/**
 * Templates table - mirrors `branches/component/BranchTable.tsx`.
 *
 * Uses the shared `Table` shell, `ActionIconButton` row actions and
 * `StatusBadge`, so the Configuration pages look and behave like Branch
 * Management.
 */

import { Eye, FileCode2, Pencil, Plus, Trash2, Upload } from 'lucide-react'
import type { ReactNode } from 'react'

import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { StatusBadge } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import { styles } from '@/core/global_theme/styles'
import type { Template } from '@/templates/service/templateService'

export interface TemplateTableProps {
  templates: Template[]
  isLoading: boolean
  busyId: number | null
  onView: (template: Template) => void
  onEdit: (template: Template) => void
  onApply: (template: Template) => void
  onDelete: (template: Template) => void
  onAdd: () => void
  title?: ReactNode
  actions?: ReactNode
  notice?: ReactNode
}

function formatDate(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString()
}

export function TemplateTable({
  templates,
  isLoading,
  busyId,
  onView,
  onEdit,
  onApply,
  onDelete,
  onAdd,
  title,
  actions,
  notice,
}: TemplateTableProps) {
  const columns: TableColumn<Template>[] = [
    {
      key: 'name',
      header: 'Template',
      render: (template) => (
        <>
          <p className={styles.table.cellActive}>{template.name}</p>
          <p className={styles.table.cellMuted}>
            {template.filename} · {template.byte_size} bytes ·{' '}
            {template.placeholder_count} placeholder(s)
          </p>
        </>
      ),
    },
    {
      key: 'default',
      header: 'Default',
      render: (template) =>
        template.is_default ? (
          <StatusBadge label="Default" tone="active" />
        ) : (
          <StatusBadge label="Custom" tone="unknown" />
        ),
    },
    {
      key: 'updated',
      header: 'Last updated',
      render: (template) => (
        <span className={styles.table.cellMuted}>
          {formatDate(template.updated_at)}
        </span>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (template) => {
        const isBusy = busyId === template.id
        return (
          <TableActions>
            <ActionIconButton
              icon={Eye}
              tone="view"
              label={`View ${template.name}`}
              title="View template"
              onClick={() => onView(template)}
            />
            <ActionIconButton
              icon={Pencil}
              tone="edit"
              label={`Edit ${template.name}`}
              title="Edit template"
              onClick={() => onEdit(template)}
            />
            <ActionIconButton
              icon={Upload}
              tone="enable"
              label={`Apply ${template.name}`}
              title="Apply to devices"
              disabled={isBusy}
              onClick={() => onApply(template)}
            />
            <ActionIconButton
              icon={Trash2}
              tone="delete"
              label={
                template.is_default
                  ? `${template.name} is a default template and cannot be deleted`
                  : `Delete ${template.name}`
              }
              title={
                template.is_default
                  ? 'Default templates cannot be deleted'
                  : 'Delete template'
              }
              disabled={template.is_default || isBusy}
              onClick={() => onDelete(template)}
            />
          </TableActions>
        )
      },
    },
  ]

  return (
    <Table
      columns={columns}
      rows={templates}
      getRowKey={(template) => template.id}
      isLoading={isLoading}
      loadingRows={4}
      rowClassName="transition hover:bg-[var(--bg-soft)]"
      tableClassName="min-w-[860px]"
      title={title}
      actions={actions}
      notice={notice}
      emptyState={
        <div className="mx-auto grid max-w-sm place-items-center text-center">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-[var(--bg-soft)] text-[var(--muted)]">
            <FileCode2 className="h-6 w-6" aria-hidden="true" />
          </span>
          <p className="m-0 mt-4 font-semibold text-[var(--main-dark)]">
            No templates registered
          </p>
          <p className="m-0 mt-1 text-sm text-[var(--muted)]">
            The six defaults are seeded on first boot; add a custom page here.
          </p>
          <button
            type="button"
            onClick={onAdd}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            New Template
          </button>
        </div>
      }
    />
  )
}
