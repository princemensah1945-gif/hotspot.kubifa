/** Line diff for the local-vs-live template comparison (no dependency). */

export type DiffKind = 'equal' | 'changed' | 'added' | 'removed'

export interface DiffRow {
  /** Local line, or null when the line only exists on the router. */
  left: string | null
  /** Live line, or null when the line only exists locally. */
  right: string | null
  kind: DiffKind
}

export interface DiffSummary {
  added: number
  removed: number
  changed: number
  identical: boolean
}

function splitLines(text: string): string[] {
  return text.replace(/\r\n/g, '\n').split('\n')
}

/** Longest-common-subsequence alignment, then pair removals with additions. */
export function diffLines(localText: string, liveText: string): DiffRow[] {
  const a = splitLines(localText)
  const b = splitLines(liveText)
  const n = a.length
  const m = b.length

  // table[i][j] = LCS length of a[i:] and b[j:]
  const table: number[][] = Array.from({ length: n + 1 }, () =>
    new Array<number>(m + 1).fill(0),
  )
  for (let i = n - 1; i >= 0; i -= 1) {
    const row = table[i] ?? []
    const below = table[i + 1] ?? []
    for (let j = m - 1; j >= 0; j -= 1) {
      row[j] =
        a[i] === b[j]
          ? (below[j + 1] ?? 0) + 1
          : Math.max(below[j] ?? 0, row[j + 1] ?? 0)
    }
  }

  const raw: DiffRow[] = []
  let i = 0
  let j = 0
  while (i < n && j < m) {
    const left = a[i] ?? ''
    const right = b[j] ?? ''
    if (left === right) {
      raw.push({ left, right, kind: 'equal' })
      i += 1
      j += 1
    } else if ((table[i + 1]?.[j] ?? 0) >= (table[i]?.[j + 1] ?? 0)) {
      raw.push({ left, right: null, kind: 'removed' })
      i += 1
    } else {
      raw.push({ left: null, right, kind: 'added' })
      j += 1
    }
  }
  while (i < n) {
    raw.push({ left: a[i] ?? '', right: null, kind: 'removed' })
    i += 1
  }
  while (j < m) {
    raw.push({ left: null, right: b[j] ?? '', kind: 'added' })
    j += 1
  }

  return pairChanges(raw)
}

/** Show a removed line and the added line that replaced it on one row. */
function pairChanges(rows: DiffRow[]): DiffRow[] {
  const out: DiffRow[] = []
  let index = 0

  while (index < rows.length) {
    const row = rows[index]
    if (!row) break

    if (row.kind === 'removed') {
      const removed: string[] = []
      const added: string[] = []
      let cursor = index
      while (cursor < rows.length && rows[cursor]?.kind === 'removed') {
        removed.push(rows[cursor]?.left ?? '')
        cursor += 1
      }
      while (cursor < rows.length && rows[cursor]?.kind === 'added') {
        added.push(rows[cursor]?.right ?? '')
        cursor += 1
      }

      const pairs = Math.max(removed.length, added.length)
      for (let p = 0; p < pairs; p += 1) {
        const left = removed[p]
        const right = added[p]
        if (left !== undefined && right !== undefined) {
          out.push({ left, right, kind: 'changed' })
        } else if (left !== undefined) {
          out.push({ left, right: null, kind: 'removed' })
        } else {
          out.push({ left: null, right: right ?? '', kind: 'added' })
        }
      }
      index = cursor
      continue
    }

    out.push(row)
    index += 1
  }

  return out
}

export function diffSummary(rows: DiffRow[]): DiffSummary {
  const summary: DiffSummary = {
    added: 0,
    removed: 0,
    changed: 0,
    identical: true,
  }
  for (const row of rows) {
    if (row.kind === 'added') summary.added += 1
    if (row.kind === 'removed') summary.removed += 1
    if (row.kind === 'changed') summary.changed += 1
    if (row.kind !== 'equal') summary.identical = false
  }
  return summary
}
