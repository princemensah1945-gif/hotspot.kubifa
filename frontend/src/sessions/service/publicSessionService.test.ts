import { describe, expect, it } from 'vitest'

import {
  formatBytes,
  formatUpdatedUtc,
} from '@/sessions/service/publicSessionService'

const MB = 1024 ** 2
const GB = 1024 ** 3

describe('formatBytes', () => {
  it('keeps fractional MB values (no truncation)', () => {
    expect(formatBytes(44.3 * MB)).toBe('44.3 MB')
    expect(formatBytes(482.7 * MB)).toBe('482.7 MB')
  })

  it('shows remaining GB with 2 decimals (526 MB of 15 GB -> 14.49 GB)', () => {
    const remainingBytes = 15 * GB - 526 * MB
    expect(formatBytes(remainingBytes)).toBe('14.49 GB')
  })

  it('never truncates 14.49 GB to 14 GB', () => {
    expect(formatBytes(14.49 * GB)).toBe('14.49 GB')
  })

  it('handles zero and small values', () => {
    expect(formatBytes(0)).toBe('0 MB')
    expect(formatBytes(512 * 1024)).toBe('512.0 KB')
  })
})

describe('formatUpdatedUtc', () => {
  it('renders a valid UTC timestamp instead of an elapsed value', () => {
    expect(formatUpdatedUtc('2026-12-29T09:47:26Z')).toBe(
      '2026-12-29 09:47:26 UTC',
    )
  })

  it('treats naive API timestamps as UTC', () => {
    expect(formatUpdatedUtc('2026-12-29T09:47:26')).toBe(
      '2026-12-29 09:47:26 UTC',
    )
  })

  it('returns a dash for missing values', () => {
    expect(formatUpdatedUtc(null)).toBe('—')
  })
})
