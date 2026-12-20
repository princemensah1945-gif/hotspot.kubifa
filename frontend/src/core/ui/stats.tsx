/** Reusable statistics card for admin dashboards. */

import { styles } from "../global_theme/styles"

export interface StatCardProps {
  label: string
  value: number | string
  hint: string
  highlight?: boolean
}

export function StatCard({ label, value, hint, highlight = false }: StatCardProps) {
  return (
    <article
      className={`rounded-md p-5 space-y-2  ${
        highlight
          ? 'bg-[color-mix(in_srgb,var(--accent)_10%,white)]'
          : 'bg-[var(--bg-main)]'
      }`}
    >
      <p className={`${styles.text.label} ${highlight ? 'text-[var(--accent)]' : 'text-[var(--muted)]'}`}>
        {label}
      </p>
      <p className={`${styles.text.h2} ${highlight ? 'text-[var(--accent)]' : 'text-[var(--main-dark)]'}`}>
        {value}
      </p>
      <p className={`${styles.text.hint} ${highlight ? 'text-[var(--accent)]' : 'text-[var(--muted)]'}`}>
        {hint}
      </p>
    </article>
  )
}
