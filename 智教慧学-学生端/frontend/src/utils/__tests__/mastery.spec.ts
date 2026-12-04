import { describe, expect, it } from 'vitest'
import {
  MASTERY_SCORE_MAX, masteryPercent, masteryRatio, masteryScore, masteryWidthPercent,
} from '../mastery'

describe('mastery scale conversion', () => {
  it('normalizes 0-1 and 0-5 to a ratio', () => {
    expect(masteryRatio(0.4, '0-1')).toBe(0.4)
    expect(masteryRatio(2.5, '0-5')).toBe(0.5)
    expect(masteryRatio(8, '0-5')).toBe(1)
    expect(masteryRatio(-1, '0-1')).toBe(0)
    expect(masteryRatio(null, '0-5')).toBeNull()
  })

  it('formats percentages and score text', () => {
    expect(masteryPercent(2.5, '0-5')).toBe('50%')
    expect(masteryPercent(0.75, '0-1')).toBe('75%')
    expect(masteryPercent(null, '0-1')).toBe('—')
    expect(masteryScore(3.24)).toBe('3.2 / 5')
    expect(masteryScore(null)).toBe('—')
    expect(MASTERY_SCORE_MAX).toBe(5)
  })

  it('maps 0-5 mastery to progress width', () => {
    expect(masteryWidthPercent(2.5)).toBe(50)
    expect(masteryWidthPercent(5)).toBe(100)
    expect(masteryWidthPercent(null)).toBe(0)
  })
})
