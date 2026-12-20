/**
 * Read-only code view for a hotspot template.
 *
 * Deliberately not a full editor (no Monaco dependency in this bundle): the
 * upload pushes the file from `app/templates/hotspot/public/`, so editing here
 * would be lost. Swap this component for Monaco later without touching the tab.
 */

import { useRef } from 'react'

interface TemplateEditorProps {
  filename: string
  value: string
  byteSize: number
  lineCount: number
  note?: string
}

const CODE =
  'font-mono text-[12.5px] leading-5 whitespace-pre tabular-nums'

export function TemplateEditor({
  filename,
  value,
  byteSize,
  lineCount,
  note,
}: TemplateEditorProps) {
  const gutterRef = useRef<HTMLPreElement>(null)

  const lineNumbers = Array.from({ length: lineCount }, (_, index) => index + 1).join(
    '\n',
  )

  return (
    <div className="overflow-hidden rounded-xl border border-[var(--text)] bg-[var(--bg-main)]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--text)] px-4 py-2.5">
        <p className="m-0 font-mono text-sm font-semibold text-[var(--main-dark)]">
          {filename}
        </p>
        <p className="m-0 text-xs text-[var(--muted)]">
          {lineCount} lines · {byteSize} bytes · local
        </p>
      </div>

      <div className="flex max-h-[560px] overflow-auto">
        <pre
          ref={gutterRef}
          aria-hidden="true"
          className={`${CODE} sticky left-0 select-none border-r border-[var(--text)] bg-[var(--bg-soft)] px-3 py-4 text-right text-[var(--muted)]`}
        >
          {lineNumbers}
        </pre>
        <pre
          className={`${CODE} m-0 flex-1 px-4 py-4 text-[var(--main-dark)]`}
          onScroll={(event) => {
            // Keep the gutter aligned while the code scrolls.
            if (gutterRef.current) {
              gutterRef.current.scrollTop = event.currentTarget.scrollTop
            }
          }}
        >
          {value}
        </pre>
      </div>

      {note ? (
        <p className="m-0 border-t border-[var(--text)] px-4 py-2.5 text-xs text-[var(--muted)]">
          {note}
        </p>
      ) : null}
    </div>
  )
}
