/**
 * Diff / compare page: local (rendered) on the left, live on the right.
 *
 * This is the only place with **Compare** and **Save & Upload** - the editor
 * view stays read-only, so an upload always follows a visible comparison.
 */

import { ArrowRightLeft, Upload } from 'lucide-react'
import { useMemo } from 'react'

import type { TemplateUploadResult } from '@/devices/service/deviceService'
import { diffLines, diffSummary, type DiffRow } from '@/devices/utils/diff'
import { styles } from '@/core/global_theme/styles'

export interface TemplateDiffProps {
  filename: string
  /** The local template with PORTAL_BASE_URL already injected. */
  localRendered: string
  /** The file currently on the router, or null before it has been fetched. */
  liveContent: string | null
  portalBaseUrl: string
  isComparing: boolean
  isUploading: boolean
  uploadResult: TemplateUploadResult | null
  error: string | null
  onCompare: () => void
  onUpload: () => void
}

const CELL = 'px-3 py-0.5 font-mono text-[12.5px] leading-5 whitespace-pre'

const ROW_TONE: Record<DiffRow['kind'], { left: string; right: string }> = {
  equal: { left: '', right: '' },
  changed: {
    left: 'bg-[color-mix(in_srgb,var(--danger)_10%,transparent)]',
    right: 'bg-[color-mix(in_srgb,var(--success)_12%,transparent)]',
  },
  removed: {
    left: 'bg-[color-mix(in_srgb,var(--danger)_14%,transparent)]',
    right: 'bg-[var(--bg-soft)]',
  },
  added: {
    left: 'bg-[var(--bg-soft)]',
    right: 'bg-[color-mix(in_srgb,var(--success)_16%,transparent)]',
  },
}

export function TemplateDiff({
  filename,
  localRendered,
  liveContent,
  portalBaseUrl,
  isComparing,
  isUploading,
  uploadResult,
  error,
  onCompare,
  onUpload,
}: TemplateDiffProps) {
  const rows = useMemo(
    () => (liveContent === null ? [] : diffLines(localRendered, liveContent)),
    [localRendered, liveContent],
  )
  const summary = useMemo(() => diffSummary(rows), [rows])

  return (
    <section className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="m-0 font-mono text-sm font-semibold text-[var(--main-dark)]">
            {filename}
          </p>
          <p className="m-0 text-xs text-[var(--muted)]">
            Local (with {portalBaseUrl}) vs live on the router
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onCompare}
            disabled={isComparing || isUploading}
            className="inline-flex items-center gap-2 rounded-lg border border-[var(--text)] px-3 py-2.5 text-sm font-semibold text-[var(--main-dark)] transition hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-60"
          >
            <ArrowRightLeft
              className={`h-4 w-4 ${isComparing ? 'animate-pulse' : ''}`}
              aria-hidden="true"
            />
            {isComparing ? 'Comparing…' : 'Compare'}
          </button>
          <button
            type="button"
            onClick={onUpload}
            disabled={isUploading || isComparing || liveContent === null}
            className={styles.button.primarySmall}
          >
            <span className="inline-flex items-center gap-2">
              <Upload className="h-4 w-4" aria-hidden="true" />
              {isUploading ? 'Uploading…' : 'Save & Upload'}
            </span>
          </button>
        </div>
      </div>

      {uploadResult ? (
        <p
          role="status"
          className="m-0 rounded-lg border border-[color-mix(in_srgb,var(--success)_35%,transparent)] bg-[color-mix(in_srgb,var(--success)_10%,white)] px-3 py-2.5 text-sm text-[color-mix(in_srgb,var(--success)_75%,black)]"
        >
          Uploaded {uploadResult.filename} ({uploadResult.bytes_written} bytes) to the
          router with PORTAL_BASE_URL = {uploadResult.portal_base_url}.
        </p>
      ) : null}

      {error ? (
        <p role="alert" className={styles.form.notice}>
          {error}
        </p>
      ) : null}

      {liveContent === null ? (
        <p className="m-0 rounded-xl border border-[var(--text)] bg-[var(--bg-main)] px-4 py-6 text-center text-sm text-[var(--muted)]">
          Fetch the live file to compare it with the local template.
        </p>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <span className="rounded-full bg-[var(--bg-soft)] px-2.5 py-1 font-semibold text-[var(--main-dark)]">
              {summary.identical
                ? 'No differences'
                : `${summary.changed} changed · ${summary.added} added · ${summary.removed} removed`}
            </span>
            <span className="text-[var(--muted)]">
              <span className="mr-1 inline-block h-2 w-2 rounded-sm bg-[color-mix(in_srgb,var(--danger)_45%,transparent)]" />
              local only
              <span className="ml-3 mr-1 inline-block h-2 w-2 rounded-sm bg-[color-mix(in_srgb,var(--success)_45%,transparent)]" />
              live only
            </span>
          </div>

          <div className="overflow-hidden rounded-xl border border-[var(--text)]">
            <div className="grid grid-cols-2 border-b border-[var(--text)] bg-[var(--bg-soft)]">
              <p className="m-0 px-3 py-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--muted)]">
                Local
              </p>
              <p className="m-0 border-l border-[var(--text)] px-3 py-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--muted)]">
                Live on router
              </p>
            </div>

            <div className="max-h-[520px] overflow-auto">
              {rows.map((row, index) => {
                const tone = ROW_TONE[row.kind]
                return (
                  <div
                    key={`diff-${index}`}
                    className="grid grid-cols-2"
                  >
                    <div className={`${CELL} ${tone.left}`}>
                      {row.left ?? ''}
                    </div>
                    <div className={`${CELL} border-l border-[var(--text)] ${tone.right}`}>
                      {row.right ?? ''}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </>
      )}
    </section>
  )
}
