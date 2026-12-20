/** Formatting helpers shared by the device details views. */

export function formatBytes(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  if (value < 1024) return `${value} B`

  const units = ['KB', 'MB', 'GB', 'TB']
  let remaining = value / 1024
  let unit = units[0] ?? 'KB'
  for (const candidate of units) {
    unit = candidate
    if (remaining < 1024) break
    remaining /= 1024
  }
  return `${remaining.toFixed(1)} ${unit}`
}

export function formatMegabytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return '—'
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

/** `1d2h29m50s` -> `1 day, 2 hours` for the uptime card. */
export function formatUptime(raw: string | null): string {
  if (!raw) return '—'
  const match = /^(?:(\d+)w)?(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/.exec(raw.trim())
  if (!match) return raw

  const [, weeks, days, hours, minutes] = match
  const parts: string[] = []
  if (weeks) parts.push(`${weeks} week${weeks === '1' ? '' : 's'}`)
  if (days) parts.push(`${days} day${days === '1' ? '' : 's'}`)
  if (hours) parts.push(`${hours} hour${hours === '1' ? '' : 's'}`)
  if (minutes && parts.length < 2) parts.push(`${minutes} min`)
  return parts.length > 0 ? parts.slice(0, 2).join(', ') : raw
}

export function percent(value: number | null, total: number | null): number | null {
  if (value === null || total === null || total <= 0) return null
  return Math.min(100, Math.max(0, Math.round((value / total) * 100)))
}
