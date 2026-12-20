/**
 * Backup tab: `.backup` files that live on the router.
 *
 * Nothing is stored on the server - the list comes from `/file`, creation calls
 * `/system/backup/save`, and download streams the file over FTP/SFTP.
 */

import { ChevronLeft, ChevronRight, Download, Plus, RefreshCw, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import type { BackupFile } from '@/devices/service/deviceService'
import {
  backupDownloadUrl,
  deviceErrorMessage,
  deviceService,
} from '@/devices/service/deviceService'
import { ActionIconButton, TableActions } from '@/core/ui/actions'
import { ModelBase } from '@/core/ui/model_base'
import { Table, type TableColumn } from '@/core/ui/table'
import { styles } from '@/core/global_theme/styles'
import { formatBytes } from '@/devices/utils/format'

const PAGE_SIZE = 10

interface BackupsTabProps {
  deviceId: number
}

export function BackupsTab({ deviceId }: BackupsTabProps) {
  const [files, setFiles] = useState<BackupFile[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [isCreating, setIsCreating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [reloadKey, setReloadKey] = useState(0)

  const [pendingDelete, setPendingDelete] = useState<BackupFile | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [isDeleting, setIsDeleting] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    deviceService
      .backups(deviceId, controller.signal)
      .then((response) => {
        if (active) setFiles(response.files)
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

  const createBackup = async () => {
    setIsCreating(true)
    setError(null)
    setNotice(null)
    try {
      const result = await deviceService.createBackup(deviceId)
      setFiles(result.files)
      setPage(1)
      setNotice('Backup created on the router.')
    } catch (caught: unknown) {
      setError(deviceErrorMessage(caught))
    } finally {
      setIsCreating(false)
    }
  }

  const download = (file: BackupFile) => {
    // Browser navigation carries the HttpOnly session cookie; the backend
    // answers with Content-Disposition: attachment.
    const link = document.createElement('a')
    link.href = backupDownloadUrl(deviceId, file.name)
    link.rel = 'noopener'
    document.body.appendChild(link)
    link.click()
    link.remove()
  }

  const handleDelete = async () => {
    if (!pendingDelete?.id) return
    setIsDeleting(true)
    setDeleteError(null)
    try {
      await deviceService.deleteBackup(deviceId, pendingDelete.id)
      setPendingDelete(null)
      setNotice(null)
      refresh()
    } catch (caught: unknown) {
      setDeleteError(deviceErrorMessage(caught))
    } finally {
      setIsDeleting(false)
    }
  }

  const total = files.length
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)
  const start = total === 0 ? 0 : (currentPage - 1) * PAGE_SIZE + 1
  const end = Math.min(currentPage * PAGE_SIZE, total)
  const visible = files.slice(
    (currentPage - 1) * PAGE_SIZE,
    currentPage * PAGE_SIZE,
  )

  const columns: TableColumn<BackupFile>[] = [
    {
      key: 'name',
      header: 'File name',
      render: (file) => (
        <span className={`${styles.table.cellActive} font-mono`}>{file.name}</span>
      ),
    },
    {
      key: 'size',
      header: 'Size',
      render: (file) => (
        <span className={`${styles.table.cellMuted} font-mono`}>
          {formatBytes(file.size)}
        </span>
      ),
    },
    {
      key: 'created',
      header: 'Created',
      render: (file) => (
        <span className={styles.table.cellMuted}>{file.created ?? '—'}</span>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      headerClassName: 'text-right',
      render: (file) => (
        <TableActions>
          <ActionIconButton
            icon={Download}
            tone="view"
            label={`Download ${file.name}`}
            title="Download backup"
            onClick={() => download(file)}
          />
          <ActionIconButton
            icon={Trash2}
            tone="delete"
            label={`Delete ${file.name}`}
            title="Delete backup"
            disabled={!file.id || isDeleting}
            onClick={() => {
              setDeleteError(null)
              setPendingDelete(file)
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
        getRowKey={(file) => file.id ?? file.name}
        isLoading={isLoading}
        loadingRows={3}
        rowClassName="transition hover:bg-[var(--bg-soft)]"
        tableClassName="min-w-[780px]"
        title={`Backups · ${total}`}
        actions={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void createBackup()}
              disabled={isCreating || isLoading}
              className="inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-3 py-2 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)] disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              {isCreating ? 'Creating…' : 'Create backup'}
            </button>
            <button
              type="button"
              onClick={refresh}
              disabled={isLoading}
              className="inline-flex items-center gap-2 rounded-lg border border-[var(--text)] px-3 py-2 text-sm font-semibold text-[var(--main-dark)] transition hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-60"
            >
              <RefreshCw
                className={`h-4 w-4 ${isLoading ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
              Refresh
            </button>
          </div>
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
            {notice ? (
              <p
                role="status"
                className="m-0 border-b border-[color-mix(in_srgb,var(--success)_30%,transparent)] bg-[color-mix(in_srgb,var(--success)_8%,white)] px-5 py-3 text-sm text-[color-mix(in_srgb,var(--success)_75%,black)]"
              >
                {notice}
              </p>
            ) : null}
          </>
        }
        emptyState={
          <p className="m-0 text-center text-sm text-[var(--muted)]">
            No backups on this router. Create one before changing the
            configuration.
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
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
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
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        ) : null}
      </div>

      <p className="m-0 border-t border-[var(--text)] px-5 py-3 text-xs text-[var(--muted)]">
        Backups are stored on the router&apos;s Files menu — never on this server.
      </p>

      <ModelBase
        open={pendingDelete !== null}
        title="Delete backup?"
        description={
          pendingDelete
            ? `${pendingDelete.name} will be removed from the router.`
            : undefined
        }
        titleId="backup-delete-title"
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
            {isDeleting ? 'Deleting…' : 'Delete backup'}
          </button>
        </div>
      </ModelBase>
    </section>
  )
}
