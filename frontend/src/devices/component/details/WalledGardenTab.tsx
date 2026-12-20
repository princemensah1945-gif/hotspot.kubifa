/**
 * Walled Garden: read the rules from the router, add one, delete one.
 *
 * Every mutation is an API write on the router (not a DB change), so the list is
 * re-read after each successful action. "Add rule" lives in the section's
 * 3-dot menu; the row action reuses the shared icon button.
 */

import { Plus, RefreshCw, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState, type FormEvent } from 'react'

import type {
  WalledGardenEntry,
  WalledGardenRuleInput,
} from '@/devices/service/deviceService'
import {
  deviceErrorMessage,
  deviceService,
} from '@/devices/service/deviceService'
import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { ModelBase } from '@/core/ui/model_base'
import { StatusBadge, type StatusTone } from '@/core/ui/status'
import { Table, type TableColumn } from '@/core/ui/table'
import { ThreeDotMenu } from '@/core/ui/threedotmenu'
import { styles } from '@/core/global_theme/styles'

const PAGE_SIZE = 10

const ORIGIN_TONES: Record<WalledGardenEntry['origin'], StatusTone> = {
  MANUAL: 'inactive',
  DYNAMIC: 'unknown',
  DISABLED: 'pending',
}

interface WalledGardenTabProps {
  deviceId: number
}

interface FormValues {
  dst_host: string
  dst_address: string
  dst_port: string
  path: string
  action: 'allow' | 'deny'
  comment: string
}

const EMPTY_FORM: FormValues = {
  dst_host: '',
  dst_address: '',
  dst_port: '',
  path: '',
  action: 'allow',
  comment: '',
}

const FIELD_CLASS = `${styles.form.input} w-full`

export function WalledGardenTab({ deviceId }: WalledGardenTabProps) {
  const [entries, setEntries] = useState<WalledGardenEntry[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [reloadKey, setReloadKey] = useState(0)

  const [isFormOpen, setIsFormOpen] = useState(false)
  const [values, setValues] = useState<FormValues>(EMPTY_FORM)
  const [formError, setFormError] = useState<string | null>(null)
  const [isSaving, setIsSaving] = useState(false)

  const [pendingDelete, setPendingDelete] = useState<WalledGardenEntry | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [isDeleting, setIsDeleting] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    deviceService
      .walledGarden(deviceId, controller.signal)
      .then((response) => {
        if (active) setEntries(response.entries)
      })
      .catch((caught: unknown) => {
        if (!active) return
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        setError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [deviceId, reloadKey])

  const refresh = useCallback(() => setReloadKey((key) => key + 1), [])

  const openForm = useCallback(() => {
    setValues(EMPTY_FORM)
    setFormError(null)
    setIsFormOpen(true)
  }, [])

  const handleAdd = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (isSaving) return

    if (!values.dst_host.trim() && !values.dst_address.trim()) {
      setFormError('Enter a destination host or an IP address/subnet.')
      return
    }

    const input: WalledGardenRuleInput = { action: values.action }
    if (values.dst_host.trim()) input.dst_host = values.dst_host.trim()
    if (values.dst_address.trim()) input.dst_address = values.dst_address.trim()
    if (values.dst_port.trim()) input.dst_port = values.dst_port.trim()
    if (values.path.trim()) input.path = values.path.trim()
    if (values.comment.trim()) input.comment = values.comment.trim()

    setIsSaving(true)
    setFormError(null)
    try {
      await deviceService.addWalledGardenRule(deviceId, input)
      setIsFormOpen(false)
      setPage(1)
      refresh()
    } catch (caught: unknown) {
      setFormError(deviceErrorMessage(caught))
    } finally {
      setIsSaving(false)
    }
  }

  const handleDelete = async () => {
    if (!pendingDelete?.id) return
    setIsDeleting(true)
    setDeleteError(null)
    try {
      await deviceService.deleteWalledGardenRule(deviceId, pendingDelete.id)
      setPendingDelete(null)
      refresh()
    } catch (caught: unknown) {
      setDeleteError(deviceErrorMessage(caught))
    } finally {
      setIsDeleting(false)
    }
  }

  const total = entries.length
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)
  const start = total === 0 ? 0 : (currentPage - 1) * PAGE_SIZE + 1
  const end = Math.min(currentPage * PAGE_SIZE, total)
  const visible = entries.slice(
    (currentPage - 1) * PAGE_SIZE,
    currentPage * PAGE_SIZE,
  )

  const columns: TableColumn<WalledGardenEntry>[] = [
    {
      key: 'target',
      header: 'Target',
      render: (entry) => (
        <>
          <p className={`m-0 font-mono ${styles.table.cellActive}`}>
            {entry.destination ?? '(any)'}
          </p>
          {entry.comment ? (
            <p className={`m-0 ${styles.table.cellMuted}`}>{entry.comment}</p>
          ) : null}
        </>
      ),
    },
    {
      key: 'port',
      header: 'Port',
      render: (entry) => (
        <span className={`${styles.table.cellMuted} font-mono`}>
          {entry.port ?? '—'}
        </span>
      ),
    },
    {
      key: 'path',
      header: 'Path',
      render: (entry) => (
        <span className={`${styles.table.cellMuted} font-mono`}>
          {entry.path ?? '—'}
        </span>
      ),
    },
    {
      key: 'action',
      header: 'Action',
      render: (entry) => (
        <StatusBadge
          label={entry.action}
          tone={entry.action === 'ALLOW' ? 'active' : 'danger'}
        />
      ),
    },
    {
      key: 'hits',
      header: 'Hits',
      render: (entry) => (
        <span className={`${styles.table.cellMuted} font-mono`}>
          {entry.hits ?? 0}
        </span>
      ),
    },
    {
      key: 'origin',
      header: 'Origin',
      render: (entry) => (
        <StatusBadge label={entry.origin} tone={ORIGIN_TONES[entry.origin]} />
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (entry) => (
        <TableActions>
          <ActionIconButton
            icon={Trash2}
            tone="delete"
            label={`Delete rule ${entry.destination ?? entry.id ?? ''}`}
            title="Delete rule"
            disabled={!entry.id || isDeleting}
            onClick={() => {
              setDeleteError(null)
              setPendingDelete(entry)
            }}
          />
        </TableActions>
      ),
    },
  ]

  return (
    <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
      <Table
        columns={columns}
        rows={visible}
        getRowKey={(entry) =>
          entry.id ?? `${entry.destination ?? 'any'}-${entry.port ?? 'any'}-${entry.comment ?? ''}`
        }
        isLoading={isLoading}
        loadingRows={5}
        rowClassName="transition hover:bg-[var(--bg-soft)]"
        tableClassName="min-w-[900px]"
        title={`Walled Garden · ${total}`}
        actions={
          <ThreeDotMenu label="Walled garden options" panelClassName="w-56">
            {(close) => (
              <div className="grid gap-2">
                <button
                  type="button"
                  onClick={() => {
                    close()
                    openForm()
                  }}
                  className="inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--accent)] px-3 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  Add rule
                </button>
                <button
                  type="button"
                  onClick={() => {
                    close()
                    refresh()
                  }}
                  className="inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--text)] px-3 py-2.5 text-sm font-semibold text-[var(--main-dark)] transition hover:border-[var(--accent)] hover:text-[var(--accent)]"
                >
                  <RefreshCw
                    className={`h-4 w-4 ${isLoading ? 'animate-spin' : ''}`}
                    aria-hidden="true"
                  />
                  Refresh
                </button>
              </div>
            )}
          </ThreeDotMenu>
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
        emptyState={
          <p className="m-0 text-center text-sm text-[var(--muted)]">
            The walled garden is empty. Add the first rule to allow a payment or
            portal domain.
          </p>
        }
      />

      <div className="flex flex-col items-center gap-3 border-t border-[var(--text)] px-5 py-4 text-[var(--muted)] sm:flex-row sm:items-center sm:justify-between">
        <p className={`m-0 ${styles.table.Showing}`}>
          Showing {start} to {end} of {total} entries
        </p>

        {totalPages > 1 ? (
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPage(currentPage - 1)}
              disabled={currentPage <= 1 || isLoading}
              aria-label="Previous page"
              className={styles.table.nextforPrev}
            >
              ‹
            </button>
            <span className={styles.table.Showing}>
              Page {currentPage} of {totalPages}
            </span>
            <button
              type="button"
              onClick={() => setPage(currentPage + 1)}
              disabled={currentPage >= totalPages || isLoading}
              aria-label="Next page"
              className={styles.table.nextforPrev}
            >
              ›
            </button>
          </div>
        ) : null}
      </div>

      <ModelBase
        open={isFormOpen}
        title="Add walled garden rule"
        description="Pushed to the router immediately: /ip/hotspot/walled-garden"
        titleId="walled-garden-add-title"
        onClose={() => {
          if (!isSaving) setIsFormOpen(false)
        }}
        isBusy={isSaving}
        panelClassName="md:max-w-lg"
        notice={
          formError ? (
            <p role="alert" className={styles.form.notice}>
              {formError}
            </p>
          ) : null
        }
      >
        <form className="grid gap-4 sm:grid-cols-2" onSubmit={handleAdd} noValidate>
          <div className="grid gap-1.5 sm:col-span-2">
            <label className={styles.form.label} htmlFor="wg-host">
              Destination host
            </label>
            <input
              id="wg-host"
              className={`${FIELD_CLASS} font-mono`}
              placeholder="*.example.com"
              value={values.dst_host}
              autoFocus
              disabled={isSaving}
              onChange={(event) =>
                setValues((current) => ({ ...current, dst_host: event.target.value }))
              }
            />
            <p className="m-0 text-xs text-[var(--muted)]">
              Domain or wildcard. Leave empty to target an IP address instead.
            </p>
          </div>

          <div className="grid gap-1.5">
            <label className={styles.form.label} htmlFor="wg-address">
              IP / subnet
            </label>
            <input
              id="wg-address"
              className={`${FIELD_CLASS} font-mono`}
              placeholder="10.0.0.0/24"
              value={values.dst_address}
              disabled={isSaving}
              onChange={(event) =>
                setValues((current) => ({
                  ...current,
                  dst_address: event.target.value,
                }))
              }
            />
          </div>

          <div className="grid gap-1.5">
            <label className={styles.form.label} htmlFor="wg-port">
              Port
            </label>
            <input
              id="wg-port"
              className={`${FIELD_CLASS} font-mono`}
              placeholder="443"
              value={values.dst_port}
              disabled={isSaving}
              onChange={(event) =>
                setValues((current) => ({ ...current, dst_port: event.target.value }))
              }
            />
          </div>

          <div className="grid gap-1.5">
            <label className={styles.form.label} htmlFor="wg-path">
              Path
            </label>
            <input
              id="wg-path"
              className={`${FIELD_CLASS} font-mono`}
              placeholder="/api"
              value={values.path}
              disabled={isSaving}
              onChange={(event) =>
                setValues((current) => ({ ...current, path: event.target.value }))
              }
            />
          </div>

          <div className="grid gap-1.5">
            <label className={styles.form.label} htmlFor="wg-action">
              Action
            </label>
            <select
              id="wg-action"
              className={FIELD_CLASS}
              value={values.action}
              disabled={isSaving}
              onChange={(event) =>
                setValues((current) => ({
                  ...current,
                  action: event.target.value as 'allow' | 'deny',
                }))
              }
            >
              <option value="allow">Allow</option>
              <option value="deny">Deny</option>
            </select>
          </div>

          <div className="grid gap-1.5 sm:col-span-2">
            <label className={styles.form.label} htmlFor="wg-comment">
              Comment
            </label>
            <input
              id="wg-comment"
              className={FIELD_CLASS}
              placeholder="E.g. expressPay checkout"
              value={values.comment}
              disabled={isSaving}
              onChange={(event) =>
                setValues((current) => ({ ...current, comment: event.target.value }))
              }
            />
          </div>

          <div className="mt-2 flex flex-col-reverse gap-2 sm:col-span-2 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={() => setIsFormOpen(false)}
              disabled={isSaving}
              className={`${styles.button.secondary} !text-gray-500`}
            >
              Cancel
            </button>
            <button type="submit" disabled={isSaving} className={styles.button.primarySmall}>
              {isSaving ? 'Adding…' : 'Add rule'}
            </button>
          </div>
        </form>
      </ModelBase>

      <ModelBase
        open={pendingDelete !== null}
        title="Delete rule?"
        description={
          pendingDelete
            ? `${pendingDelete.destination ?? '(any)'} will be removed from the router's walled garden.`
            : undefined
        }
        titleId="walled-garden-delete-title"
        onClose={() => {
          if (!isDeleting) setPendingDelete(null)
        }}
        isBusy={isDeleting}
        panelClassName="md:max-w-md"
        notice={
          deleteError ? (
            <p role="alert" className={styles.modal.notice}>
              {deleteError}
            </p>
          ) : null
        }
      >
        <div className="mt-2 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button
            type="button"
            onClick={() => setPendingDelete(null)}
            disabled={isDeleting}
            className={`${styles.button.secondary} !text-gray-500`}
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => void handleDelete()}
            disabled={isDeleting}
            className={styles.button.danger}
          >
            {isDeleting ? 'Deleting…' : 'Delete rule'}
          </button>
        </div>
      </ModelBase>
    </section>
  )
}
