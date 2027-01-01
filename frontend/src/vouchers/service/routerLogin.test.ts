import { afterEach, describe, expect, it, vi } from 'vitest'

import { buildStatusDestination } from '@/vouchers/service/routerLogin'

describe('buildStatusDestination', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('builds /status with the handoff token instead of the branch packages URL', () => {
    vi.stubGlobal('window', {
      location: { origin: 'https://hotspot.kubifa.com' },
    })
    expect(buildStatusDestination('handoff-abc')).toBe(
      'https://hotspot.kubifa.com/status?token=handoff-abc',
    )
    expect(buildStatusDestination(null)).toBe(
      'https://hotspot.kubifa.com/status',
    )
  })
})
