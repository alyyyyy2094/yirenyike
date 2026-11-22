import { describe, expect, it } from 'vitest'
import { normalizeLearningEntry, resolveLearningEntry } from '../entry'

describe('default learning entry', () => {
  it('normalizes only supported values', () => {
    expect(normalizeLearningEntry('runtime')).toBe('runtime')
    expect(normalizeLearningEntry(' LEGACY ')).toBe('legacy')
    expect(normalizeLearningEntry('v2')).toBeNull()
    expect(normalizeLearningEntry(['runtime'])).toBeNull()
  })

  it('keeps legacy as the safe default', () => {
    expect(resolveLearningEntry(undefined, undefined)).toBe('legacy')
    expect(resolveLearningEntry('bad', 'bad')).toBe('legacy')
  })

  it('lets an explicit query override the build default', () => {
    expect(resolveLearningEntry('runtime', 'legacy')).toBe('runtime')
    expect(resolveLearningEntry('legacy', 'runtime')).toBe('legacy')
  })

  it('uses the build default when the query is absent or invalid', () => {
    expect(resolveLearningEntry(undefined, 'runtime')).toBe('runtime')
    expect(resolveLearningEntry('bad', 'runtime')).toBe('runtime')
  })
})
