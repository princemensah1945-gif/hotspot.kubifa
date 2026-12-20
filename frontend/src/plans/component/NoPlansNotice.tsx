/** Shown when no access bundles are published (the dummy state today). */
export function NoPlansNotice() {
  return (
    <div className="grid place-items-center rounded-full bg-[var(--bg-soft)] p-6">
      <p className="m-0 text-center text-xs font-semibold uppercase leading-relaxed tracking-[0.14em] text-[var(--muted)]">
        No plans available.
      </p>
    </div>
  )
}
