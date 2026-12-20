/** Reusable three-dot (kebab) menu with a click-away popover. */

import { MoreVertical } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'

export interface ThreeDotMenuProps {
  /** Accessible name for the trigger and the popover. */
  label?: string
  /** Extra classes for the popover panel (e.g. a width). */
  panelClassName?: string
  /** Extra classes for the wrapper. */
  className?: string
  /** Render the popover content; call `close` to dismiss the menu. */
  children: (close: () => void) => ReactNode
}

export function ThreeDotMenu({
  label = 'Open menu',
  panelClassName = '',
  className = '',
  children,
}: ThreeDotMenuProps) {
  const [open, setOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!open) return

    const handlePointerDown = (event: MouseEvent) => {
      if (!containerRef.current?.contains(event.target as Node)) setOpen(false)
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }

    document.addEventListener('mousedown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [open])

  const close = () => setOpen(false)

  return (
    <div className={`relative ${className}`} ref={containerRef}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        className="grid h-9 w-9 place-items-center rounded-lg border border-[var(--text)] bg-[var(--bg-soft)] text-[var(--muted)] transition hover:border-[var(--accent)] hover:text-[var(--accent)]"
      >
        <MoreVertical className="h-5 w-5" aria-hidden="true" />
      </button>

      {open ? (
        <div
          role="dialog"
          aria-label={label}
          className={`absolute right-0 z-30 mt-2 rounded-xl border border-[var(--text)] bg-[var(--bg-main)] p-4 shadow-panel ${panelClassName}`}
        >
          {children(close)}
        </div>
      ) : null}
    </div>
  )
}
