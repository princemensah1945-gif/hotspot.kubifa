interface FooterProps {
  /** Admin shell: fill the available column instead of a centred max width. */
  fullWidth?: boolean
}

/** Public footer: copyright + credit. Design only, no links wired yet. */
export function Footer({ fullWidth = false }: FooterProps) {
  return (
    <footer className="mt-auto w-full border-t border-[var(--text)]">
      <div
        className={`flex w-full flex-col items-center justify-between gap-1 px-4 py-5 text-center text-xs text-[var(--muted)] md:flex-row md:px-6 md:py-6 md:text-left xl:px-8 ${
          fullWidth ? '' : 'mx-auto max-w-7xl'
        }`}
      >
        <p className="m-0">© 2026 Jojo&rsquo;s Community Network. All Rights Reserved.</p>
        <p className="m-0">
          Website by{' '}
          <span className="font-semibold text-[var(--accent)]">
            Jojo&rsquo;s Community Network
          </span>
        </p>
      </div>
    </footer>
  )
}
