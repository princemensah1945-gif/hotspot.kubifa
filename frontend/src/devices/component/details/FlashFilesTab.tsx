/**
 * Flash / Files tab.
 *
 * Stage 1 (editor): pick a local template, read it. Only "Fetch live" here.
 * Stage 2 (diff):   local (with PORTAL_BASE_URL injected) vs the live file,
 *                   with **Compare** and **Save & Upload** - the upload always
 *                   sends the local template and cannot be reached from stage 1.
 */

import { DownloadCloud, FileCode2, Loader2, RotateCcw } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'

import type {
  FileComparisonStatus,
  LiveTemplate,
  LocalTemplate,
  TemplateCatalog,
  TemplateComparison,
  TemplateUploadResult,
} from '@/devices/service/deviceService'
import {
  deviceErrorMessage,
  deviceService,
} from '@/devices/service/deviceService'
import { TemplateDiff } from '@/devices/component/details/TemplateDiff'
import { TemplateEditor } from '@/devices/component/details/TemplateEditor'
import { styles } from '@/core/global_theme/styles'

interface FlashFilesTabProps {
  deviceId: number
}

type Mode = 'editor' | 'diff'

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

const STATUS_TONE: Record<FileComparisonStatus, string> = {
  MATCH:
    'bg-[color-mix(in_srgb,var(--success)_14%,white)] text-[color-mix(in_srgb,var(--success)_75%,black)]',
  MISMATCH: 'bg-[color-mix(in_srgb,var(--danger)_12%,white)] text-[var(--danger)]',
  MISSING: 'bg-[var(--bg-soft)] text-[var(--muted)]',
}

function FileStatusBadge({
  status,
  title,
}: {
  status: FileComparisonStatus
  title?: string
}) {
  return (
    <span
      title={title}
      className={`shrink-0 rounded-full px-1.5 py-0.5 text-[9.5px] font-bold tracking-[0.04em] ${STATUS_TONE[status]}`}
    >
      {status}
    </span>
  )
}

export function FlashFilesTab({ deviceId }: FlashFilesTabProps) {
  const [catalog, setCatalog] = useState<TemplateCatalog | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [local, setLocal] = useState<LocalTemplate | null>(null)
  const [live, setLive] = useState<LiveTemplate | null>(null)
  const [mode, setMode] = useState<Mode>('editor')

  const [isLoadingList, setIsLoadingList] = useState(true)
  const [isLoadingLocal, setIsLoadingLocal] = useState(false)
  const [isFetchingLive, setIsFetchingLive] = useState(false)
  const [isUploading, setIsUploading] = useState(false)

  const [listError, setListError] = useState<string | null>(null)
  const [localError, setLocalError] = useState<string | null>(null)
  const [liveError, setLiveError] = useState<string | null>(null)
  const [uploadResult, setUploadResult] = useState<TemplateUploadResult | null>(null)
  const [comparisons, setComparisons] = useState<TemplateComparison[]>([])
  const [comparisonError, setComparisonError] = useState<string | null>(null)
  const [isComparingAll, setIsComparingAll] = useState(false)
  const [comparisonKey, setComparisonKey] = useState(0)

  // ------------------------------------------------------------ file list --
  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoadingList(true)
    setListError(null)

    deviceService
      .files(deviceId, false, controller.signal)
      .then((response) => {
        if (!active) return
        setCatalog(response)
        setSelected((current) => current ?? response.local[0] ?? null)
      })
      .catch((caught: unknown) => {
        if (!active || isAbort(caught)) return
        setListError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoadingList(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [deviceId])

  // ------------------------------------------------- Local vs Live hashes --
  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsComparingAll(true)
    setComparisonError(null)

    deviceService
      .compareFiles(deviceId, controller.signal)
      .then((rows) => {
        if (active) setComparisons(rows)
      })
      .catch((caught: unknown) => {
        if (!active || isAbort(caught)) return
        setComparisonError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsComparingAll(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [deviceId, comparisonKey])

  // --------------------------------------------------------- local content --
  useEffect(() => {
    if (selected === null) {
      setLocal(null)
      return
    }

    const controller = new AbortController()
    let active = true

    setIsLoadingLocal(true)
    setLocalError(null)
    setLive(null)
    setMode('editor')
    setUploadResult(null)
    setLiveError(null)

    deviceService
      .localTemplate(deviceId, selected, controller.signal)
      .then((response) => {
        if (active) setLocal(response)
      })
      .catch((caught: unknown) => {
        if (!active || isAbort(caught)) return
        setLocalError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoadingLocal(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [deviceId, selected])

  // ---------------------------------------------------------------- actions --
  const fetchLive = useCallback(async () => {
    if (selected === null) return
    setIsFetchingLive(true)
    setLiveError(null)
    try {
      const response = await deviceService.liveTemplate(deviceId, selected)
      setLive(response)
      setMode('diff')
    } catch (caught: unknown) {
      setLiveError(deviceErrorMessage(caught))
    } finally {
      setIsFetchingLive(false)
    }
  }, [deviceId, selected])

  const upload = useCallback(async () => {
    if (selected === null) return
    setIsUploading(true)
    setLiveError(null)
    setUploadResult(null)
    try {
      const result = await deviceService.uploadTemplate(deviceId, selected)
      setUploadResult(result)
      // Re-read the router so the diff immediately shows "No differences".
      setComparisonKey((value) => value + 1)
      try {
        setLive(await deviceService.liveTemplate(deviceId, selected))
      } catch {
        // Keep the previous live copy; the upload itself already succeeded.
      }
    } catch (caught: unknown) {
      setLiveError(deviceErrorMessage(caught))
    } finally {
      setIsUploading(false)
    }
  }, [deviceId, selected])

  const files = useMemo(() => catalog?.local ?? [], [catalog])

  const comparisonByFile = useMemo(() => {
    const map: Record<string, TemplateComparison> = {}
    for (const row of comparisons) map[row.filename] = row
    return map
  }, [comparisons])

  const counts = useMemo(
    () => ({
      match: comparisons.filter((row) => row.status === 'MATCH').length,
      mismatch: comparisons.filter((row) => row.status === 'MISMATCH').length,
      missing: comparisons.filter((row) => row.status === 'MISSING').length,
    }),
    [comparisons],
  )

  // ------------------------------------------------------------------ view --
  return (
    <section className="grid gap-4 lg:grid-cols-[220px_1fr]">
      <aside className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] p-3 shadow-sm">
        <p className="m-0 px-2 pb-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--muted)]">
          Templates · {files.length}
        </p>

        {comparisonError ? (
          <p className="m-0 px-2 pb-2 text-[11px] text-[var(--danger)]">
            {comparisonError}
          </p>
        ) : isComparingAll ? (
          <p className="m-0 flex items-center gap-1.5 px-2 pb-2 text-[11px] text-[var(--muted)]">
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
            Comparing with router…
          </p>
        ) : (
          <p className="m-0 px-2 pb-2 text-[11px] text-[var(--muted)]">
            <span className="font-semibold text-[color-mix(in_srgb,var(--success)_75%,black)]">
              {counts.match} MATCH
            </span>{' '}
            ·{' '}
            <span className="font-semibold text-[var(--danger)]">
              {counts.mismatch} MISMATCH
            </span>{' '}
            · {counts.missing} MISSING
          </p>
        )}

        {isLoadingList ? (
          <p className="m-0 flex items-center gap-2 px-2 py-3 text-sm text-[var(--muted)]">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            Loading…
          </p>
        ) : null}

        {listError ? (
          <p role="alert" className="m-0 px-2 py-2 text-xs text-[var(--danger)]">
            {listError}
          </p>
        ) : null}

        {!isLoadingList && files.length === 0 ? (
          <p className="m-0 px-2 py-2 text-xs text-[var(--muted)]">
            No local templates found in
            <span className="font-mono"> app/templates/hotspot/public</span>.
          </p>
        ) : null}

        <ul className="m-0 grid list-none gap-1 p-0">
          {files.map((file) => {
            const isActive = file === selected
            const comparison = comparisonByFile[file]
            return (
              <li key={file}>
                <button
                  type="button"
                  onClick={() => setSelected(file)}
                  aria-current={isActive ? 'true' : undefined}
                  className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left font-mono text-[12.5px] transition ${
                    isActive
                      ? 'bg-[color-mix(in_srgb,var(--accent)_12%,white)] font-semibold text-[var(--accent)]'
                      : 'text-[var(--main-dark)] hover:bg-[var(--bg-soft)]'
                  }`}
                >
                  <FileCode2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span className="min-w-0 flex-1 truncate">{file}</span>
                  {comparison ? (
                    <FileStatusBadge
                      status={comparison.status}
                      title={comparison.live_error ?? undefined}
                    />
                  ) : null}
                </button>
              </li>
            )
          })}
        </ul>
      </aside>

      <div className="grid gap-3">
        {selected !== null && comparisonByFile[selected] ? (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--text)] bg-[var(--bg-main)] px-3 py-2">
            <FileStatusBadge
              status={comparisonByFile[selected]!.status}
              title={comparisonByFile[selected]!.live_error ?? undefined}
            />
            <span className="font-mono text-[11.5px] text-[var(--muted)]">
              local {comparisonByFile[selected]!.local_hash.slice(0, 12)}…
              {' · '}
              live {comparisonByFile[selected]!.live_hash?.slice(0, 12) ?? '—'}
            </span>
            {comparisonByFile[selected]!.live_error ? (
              <span className="text-[11.5px] text-[var(--danger)]">
                {comparisonByFile[selected]!.live_error}
              </span>
            ) : null}
          </div>
        ) : null}

        {selected === null ? (
          <p className="m-0 rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] px-4 py-10 text-center text-sm text-[var(--muted)]">
            Select a template to view it.
          </p>
        ) : null}

        {selected !== null && mode === 'editor' ? (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className={`m-0 ${styles.text.hint}`}>
                Read-only view of the local file. The portal URL is injected when
                you upload from the diff view.
              </p>
              <button
                type="button"
                onClick={() => void fetchLive()}
                disabled={isFetchingLive || isLoadingLocal || local === null}
                className="inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-3 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {isFetchingLive ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <DownloadCloud className="h-4 w-4" aria-hidden="true" />
                )}
                {isFetchingLive ? 'Fetching…' : 'Fetch live from router'}
              </button>
            </div>

            {liveError ? (
              <p role="alert" className={styles.form.notice}>
                {liveError}
              </p>
            ) : null}

            {localError ? (
              <p role="alert" className={styles.form.notice}>
                {localError}
              </p>
            ) : null}

            {isLoadingLocal && local === null ? (
              <div className="h-64 animate-pulse rounded-xl bg-[var(--bg-soft)]" />
            ) : null}

            {local ? (
              <TemplateEditor
                filename={local.filename}
                value={local.content}
                byteSize={local.byte_size}
                lineCount={local.line_count}
                note={
                  local.placeholder_count > 0
                    ? `${local.placeholder_count} × {{PORTAL_BASE_URL}} will become ${local.portal_base_url} on upload.`
                    : 'No {{PORTAL_BASE_URL}} placeholder found - the portal link will not be injected.'
                }
              />
            ) : null}
          </>
        ) : null}

        {selected !== null && mode === 'diff' ? (
          <>
            <button
              type="button"
              onClick={() => setMode('editor')}
              className="inline-flex w-fit items-center gap-2 rounded-lg border border-[var(--text)] px-3 py-2 text-xs font-semibold text-[var(--muted)] transition hover:border-[var(--accent)] hover:text-[var(--accent)]"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              Back to editor
            </button>

            <TemplateDiff
              filename={selected}
              localRendered={
                comparisonByFile[selected]?.local_rendered ?? local?.rendered ?? ''
              }
              liveContent={live?.content ?? null}
              portalBaseUrl={local?.portal_base_url ?? ''}
              isComparing={isFetchingLive}
              isUploading={isUploading}
              uploadResult={uploadResult}
              error={liveError}
              onCompare={() => void fetchLive()}
              onUpload={() => void upload()}
            />
          </>
        ) : null}
      </div>
    </section>
  )
}
