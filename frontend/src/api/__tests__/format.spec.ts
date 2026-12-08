import { describe, expect, it } from 'vitest'

import { duration, isoDay, money } from '@/format'

describe('formatting', () => {
  it('formats minor units as rupees', () => {
    expect(money(49900)).toBe('₹499.00')
    expect(money(12345678)).toBe('₹1,23,456.78')
  })

  it('formats durations', () => {
    expect(duration(45)).toBe('45 min')
    expect(duration(60)).toBe('1 h')
    expect(duration(90)).toBe('1 h 30 min')
  })

  it('formats a local day for date inputs', () => {
    expect(isoDay(new Date(2030, 0, 7))).toBe('2030-01-07')
  })
})
