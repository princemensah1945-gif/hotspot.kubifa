/**
 * Monaco-based hotspot template editor.
 *
 * Layout: MikroTik variable sidebar · editor · live preview iframe.
 * The preview substitutes `{{PORTAL_BASE_URL}}`, `{{BRANCH_SLUG}}` and
 * `{{PORTAL_KEY}}` locally so the admin sees the page roughly as the router
 * will serve it; `$(...)` tokens are left for RouterOS at runtime.
 */

import Editor, { type OnMount } from '@monaco-editor/react'
import { Braces, Eye } from 'lucide-react'
import { useCallback, useMemo, useRef } from 'react'
import type { editor } from 'monaco-editor'

import { TOWER_BACKGROUND_URL } from '@/core/background'

const PORTAL_PLACEHOLDER = '{{PORTAL_BASE_URL}}'
const BRANCH_SLUG_PLACEHOLDER = '{{BRANCH_SLUG}}'
const PORTAL_KEY_PLACEHOLDER = '{{PORTAL_KEY}}'
const BACKGROUND_IMAGE_PLACEHOLDER = '{{BACKGROUND_IMAGE}}'
/** Sample identity used only by the preview; the real value is per device. */
const PREVIEW_BRANCH_SLUG = 'gomoa'
const PREVIEW_PORTAL_KEY = 'a8f92c4e1b7d3096f4a2e8c1d5b9037e'

const MIKROTIK_VARIABLES: ReadonlyArray<{ token: string; hint: string }> = [
  { token: '$(mac)', hint: 'Client MAC address' },
  { token: '$(ip)', hint: 'Client IP address' },
  { token: '$(username)', hint: 'Login / voucher name' },
  { token: '$(link-login-only)', hint: 'Login endpoint' },
  { token: '$(link-orig)', hint: 'Original requested URL' },
  { token: '$(error)', hint: 'Error text (error.html)' },
  { token: '$(interface-name)', hint: 'Hotspot interface' },
  { token: '$(session-timeout)', hint: 'Session timeout' },
  { token: '$(uptime)', hint: 'Session uptime' },
  { token: '$(bytes-in-nice)', hint: 'Downloaded bytes' },
  { token: '$(bytes-out-nice)', hint: 'Uploaded bytes' },
]

export interface TemplateEditorPaneProps {
  filename: string
  value: string
  onChange?: (value: string) => void
  readOnly?: boolean
  /** URL used only for the preview; the real injection happens server-side. */
  portalBaseUrl?: string
}

export function TemplateEditorPane({
  filename,
  value,
  onChange,
  readOnly = false,
  portalBaseUrl = 'http://localhost:8000',
}: TemplateEditorPaneProps) {
  const editorRef = useRef<editor.IStandaloneCodeEditor | null>(null)

  const handleMount: OnMount = useCallback((instance) => {
    editorRef.current = instance
  }, [])

  const insertVariable = useCallback(
    (token: string) => {
      const instance = editorRef.current
      if (!instance || readOnly) return
      const selection = instance.getSelection()
      if (!selection) return
      instance.executeEdits('insert-variable', [
        { range: selection, text: token, forceMoveMarkers: true },
      ])
      instance.focus()
    },
    [readOnly],
  )

  const preview = useMemo(
    () =>
      value
        .split(PORTAL_PLACEHOLDER)
        .join(portalBaseUrl.replace(/\/+$/, ''))
        .split(BACKGROUND_IMAGE_PLACEHOLDER)
        .join(TOWER_BACKGROUND_URL)
        .split(BRANCH_SLUG_PLACEHOLDER)
        .join(PREVIEW_BRANCH_SLUG)
        .split(PORTAL_KEY_PLACEHOLDER)
        .join(PREVIEW_PORTAL_KEY),
    [portalBaseUrl, value],
  )

  const placeholderCount = useMemo(() => {
    const portal = value.split(PORTAL_PLACEHOLDER).length - 1
    const slug = value.split(BRANCH_SLUG_PLACEHOLDER).length - 1
    const key = value.split(PORTAL_KEY_PLACEHOLDER).length - 1
    return Math.max(0, portal + slug + key)
  }, [value])

  return (
    <div className="grid gap-3 lg:grid-cols-[170px_1fr]">
      <aside className="rounded-xl border border-[var(--text)] bg-[var(--bg-main)] p-2">
        <p className="m-0 flex items-center gap-2 px-2 pb-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--muted)]">
          <Braces className="h-3.5 w-3.5" aria-hidden="true" />
          MikroTik variables
        </p>
        <ul className="m-0 grid list-none gap-1 p-0">
          {MIKROTIK_VARIABLES.map((variable) => (
            <li key={variable.token}>
              <button
                type="button"
                onClick={() => insertVariable(variable.token)}
                disabled={readOnly}
                title={variable.hint}
                className="w-full rounded-md px-2 py-1.5 text-left font-mono text-[11.5px] text-[var(--main-dark)] transition hover:bg-[var(--bg-soft)] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {variable.token}
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <div className="grid gap-3 xl:grid-cols-2">
        <section className="overflow-hidden rounded-xl border border-[var(--text)] bg-[var(--bg-main)]">
          <div className="flex items-center justify-between border-b border-[var(--text)] px-3 py-2">
            <p className="m-0 font-mono text-xs font-semibold text-[var(--main-dark)]">
              {filename || 'template.html'}
            </p>
            <p className="m-0 text-[11px] text-[var(--muted)]">
              {placeholderCount} × placeholders
            </p>
          </div>
          <Editor
            height="360px"
            language="html"
            theme="light"
            value={value}
            onChange={(next) => onChange?.(next ?? '')}
            onMount={handleMount}
            loading={
              <span className="grid h-[360px] place-items-center text-sm text-[var(--muted)]">
                Loading editor…
              </span>
            }
            options={{
              readOnly,
              minimap: { enabled: false },
              fontSize: 12.5,
              lineNumbers: 'on',
              wordWrap: 'on',
              scrollBeyondLastLine: false,
              tabSize: 2,
              renderWhitespace: 'selection',
              automaticLayout: true,
            }}
          />
        </section>

        <section className="overflow-hidden rounded-xl border border-[var(--text)] bg-[var(--bg-main)]">
          <div className="flex items-center justify-between border-b border-[var(--text)] px-3 py-2">
            <p className="m-0 flex items-center gap-2 text-xs font-semibold text-[var(--main-dark)]">
              <Eye className="h-3.5 w-3.5" aria-hidden="true" />
              Preview
            </p>
            <p className="m-0 text-[11px] text-[var(--muted)]">
              preview uses /{PREVIEW_BRANCH_SLUG}/{PREVIEW_PORTAL_KEY.slice(0, 8)}…
            </p>
          </div>
          {/*
            sandbox="" disables scripts: the preview is a visual mock, not a
            live captive portal, so template JS must not run on the admin origin.
          */}
          <iframe
            title={`Preview of ${filename || 'template'}`}
            srcDoc={preview}
            sandbox=""
            className="h-[360px] w-full bg-white"
          />
        </section>
      </div>
    </div>
  )
}
