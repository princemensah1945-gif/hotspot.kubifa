import { describe, expect, it } from 'vitest'

import { parseDataLimitGb } from '@/plans/component/PlanFormModal'

describe('parseDataLimitGb', () => {
  it('accepts decimal GB amounts', () => {
    expect(parseDataLimitGb('7.7')).toBe(7.7)
    expect(parseDataLimitGb('8.2')).toBe(8.2)
    expect(parseDataLimitGb('8.5')).toBe(8.5)
    expect(parseDataLimitGb('0.5')).toBe(0.5)
    expect(parseDataLimitGb('10')).toBe(10)
  })

  it('treats blank as unlimited (null)', () => {
    expect(parseDataLimitGb('')).toBeNull()
    expect(parseDataLimitGb('   ')).toBeNull()
  })

  it('rejects invalid values with NaN', () => {
    expect(Number.isNaN(parseDataLimitGb('abc'))).toBe(true)
    expect(Number.isNaN(parseDataLimitGb('-1'))).toBe(true)
    expect(Number.isNaN(parseDataLimitGb('7.777'))).toBe(true)
    expect(Number.isNaN(parseDataLimitGb('0'))).toBe(true)
  })
})
