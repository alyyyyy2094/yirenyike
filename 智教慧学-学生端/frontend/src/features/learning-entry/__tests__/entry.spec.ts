import { describe, expect, it } from 'vitest'
import { normalizeLearningEntry, resolveLearningEntry, runtimeEntryForAssignedVersion } from '../entry'

describe('default learning entry', () => {
  it('normalizes only supported values', () => {
    expect(normalizeLearningEntry('runtime')).toBe('runtime')
    expect(normalizeLearningEntry(' AUTO ')).toBe('auto')
    expect(normalizeLearningEntry(' LEGACY ')).toBe('legacy')
    expect(normalizeLearningEntry('v2')).toBeNull()
    expect(normalizeLearningEntry(['runtime'])).toBeNull()
  })

  it('uses auto as the safe default for backend-assigned rollout', () => {
    expect(resolveLearningEntry(undefined, undefined)).toBe('auto')
    expect(resolveLearningEntry('bad', 'bad')).toBe('auto')
  })

  it('lets an explicit query override the build default', () => {
    expect(resolveLearningEntry('runtime', 'legacy')).toBe('runtime')
    expect(resolveLearningEntry('legacy', 'runtime')).toBe('legacy')
    expect(resolveLearningEntry('auto', 'runtime')).toBe('auto')
  })

  it('uses the build default when the query is absent or invalid', () => {
    expect(resolveLearningEntry(undefined, 'runtime')).toBe('runtime')
    expect(resolveLearningEntry(undefined, 'auto')).toBe('auto')
    expect(resolveLearningEntry('bad', 'runtime')).toBe('runtime')
  })

  it('maps backend assigned version to new or legacy entry', () => {
    expect(runtimeEntryForAssignedVersion('p5')).toBe(true)
    expect(runtimeEntryForAssignedVersion('p4')).toBe(true)
    expect(runtimeEntryForAssignedVersion('p3')).toBe(false)
    expect(runtimeEntryForAssignedVersion(null)).toBe(false)
    expect(runtimeEntryForAssignedVersion('')).toBe(false)
  })
})
