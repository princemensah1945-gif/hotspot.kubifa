/** UTC and duration formatters for Schedules & Logs. */

export function formatUtcTimestamp(value: string | null | undefined): string {
  if (!value) return '—'
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)
  const parsed = new Date(hasZone ? value : `${value}Z`)
  if (Number.isNaN(parsed.getTime())) return '—'
  const pad = (part: number) => String(part).padStart(2, '0')
  return `${parsed.getUTCFullYear()}-${pad(parsed.getUTCMonth() + 1)}-${pad(
    parsed.getUTCDate(),
  )} ${pad(parsed.getUTCHours())}:${pad(parsed.getUTCMinutes())}:${pad(
    parsed.getUTCSeconds(),
  )} UTC`
}

export function formatDurationMs(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  return `${new Intl.NumberFormat('en-US').format(Math.max(0, value))} ms`
}

export function formatDurationShort(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  if (value < 1000) return `${Math.max(0, value)} ms`
  const seconds = Number((value / 1000).toFixed(1))
  return `${seconds}s`
}
