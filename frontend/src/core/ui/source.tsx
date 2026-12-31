/** Coloured pill shared by the Global Ledger and the dashboard recent list. */

export type SourceKind = 'EXPRESSPAY' | 'MOMO' | 'VOUCHER'

export const PILL_BASE =
  'inline-flex rounded-full px-2 py-0.5 text-[11px] font-bold uppercase tracking-[0.06em]'

const TONES: Record<'money' | 'voucher', string> = {
  money:
    'bg-[color-mix(in_srgb,var(--accent)_14%,white)] text-[color-mix(in_srgb,var(--accent)_70%,black)]',
  voucher:
    'bg-[color-mix(in_srgb,var(--pending)_16%,white)] text-[color-mix(in_srgb,var(--pending)_70%,black)]',
}

const LABELS: Record<string, string> = {
  EXPRESSPAY: 'MoMo',
  MOMO: 'MoMo',
  VOUCHER: 'Voucher',
}

export function sourceTone(source: string): 'money' | 'voucher' {
  return source.toUpperCase() === 'VOUCHER' ? 'voucher' : 'money'
}

export function pillClass(tone: 'money' | 'voucher'): string {
  return `${PILL_BASE} ${TONES[tone]}`
}

export function SourceBadge({ source }: { source: string }) {
  const normalized = source.toUpperCase()
  return (
    <span className={pillClass(sourceTone(normalized))}>
      {LABELS[normalized] ?? source}
    </span>
  )
}