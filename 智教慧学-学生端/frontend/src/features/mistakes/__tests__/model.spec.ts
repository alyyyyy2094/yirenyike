import { describe, expect, it } from 'vitest'
import type { MistakePattern, MistakePatternEntry } from '@/api/mistakes'
import {
  barWidth, bookHasPattern, chartItems, defaultMistakeFilter, dominantType, entryKey,
  filterMistakes, groupMistakes, patternKey, PATTERN_PAGE_SIZE, practiceLocation,
  severityClass, severityOf, typeChips,
} from '../model'

function pattern(overrides: Partial<MistakePattern> = {}): MistakePattern {
  return {
    course_id: 1,
    kg_id: 10,
    node_name: '栈',
    wrong_question_count: 3,
    question_type_counts: { single_choice: 2, fill_blank: 1 },
    last_recorded_at: '2026-12-04T08:00:00Z',
    summary: '栈的入栈顺序错误',
    ...overrides,
  }
}

function entry(overrides: Partial<MistakePatternEntry> = {}): MistakePatternEntry {
  return {
    id: 1,
    course_id: 1,
    kg_id: 10,
    node_name: '栈',
    kg_node_name: '栈',
    kg_node_uid: null,
    question_type: 'single_choice',
    description: '把入栈顺序记反了',
    suggestion: '先画栈顶指针',
    evidence: '两题同类错误',
    source: 'insight',
    status: 'active',
    created_at: '2026-12-04T08:00:00Z',
    updated_at: '2026-12-04T08:00:00Z',
    resolved_at: null,
    ...overrides,
  }
}

describe('mistake severity', () => {
  it('uses 3 and 2 wrong-question thresholds', () => {
    expect(severityOf(3)).toBe('high')
    expect(severityOf(2)).toBe('medium')
    expect(severityOf(1)).toBe('low')
    expect(severityClass(3)).toBe('high')
    expect(severityClass(2)).toBe('medium')
    expect(severityClass(1)).toBe('low')
  })

  it('groups and picks the most urgent default filter', () => {
    const groups = groupMistakes([
      pattern({ node_name: 'A', wrong_question_count: 4 }),
      pattern({ node_name: 'B', wrong_question_count: 2 }),
      pattern({ node_name: 'C', wrong_question_count: 1 }),
      pattern({ node_name: 'D', wrong_question_count: 3 }),
    ])
    expect(groups.high.map(item => item.node_name)).toEqual(['A', 'D'])
    expect(groups.medium.map(item => item.node_name)).toEqual(['B'])
    expect(groups.low.map(item => item.node_name)).toEqual(['C'])
    expect(defaultMistakeFilter(groups)).toBe('high')
    expect(defaultMistakeFilter({ high: [], medium: groups.medium, low: groups.low })).toBe('medium')
    expect(defaultMistakeFilter({ high: [], medium: [], low: groups.low })).toBe('all')
  })

  it('sorts the concentration chart and sizes bars with a visible minimum', () => {
    const rows = Array.from({ length: 10 }, (_, index) =>
      pattern({ node_name: `N${index}`, wrong_question_count: index + 1 }))
    expect(chartItems(rows).map(item => item.wrong_question_count)).toEqual([10, 9, 8, 7, 6, 5, 4, 3])
    expect(barWidth(10, 10)).toBe('100%')
    expect(barWidth(1, 10)).toBe('10%')
    expect(barWidth(0, 10)).toBe('8%')
  })

  it('searches node names before applying the severity filter', () => {
    const rows = [
      pattern({ node_name: '二叉树', wrong_question_count: 1 }),
      pattern({ node_name: '栈', wrong_question_count: 4 }),
    ]
    expect(filterMistakes(rows, 'low', '二叉').map(item => item.node_name)).toEqual(['二叉树'])
    expect(filterMistakes(rows, 'high', '栈').map(item => item.node_name)).toEqual(['栈'])
    expect(filterMistakes(rows, 'low', '')).toEqual([rows[0]])
    expect(filterMistakes(rows, 'all', '')).toHaveLength(2)
  })
})

describe('mistake book keys', () => {
  it('uses the same graph-node-type key as the backend', () => {
    expect(entryKey(1, '栈', 'single_choice')).toBe('1:栈:single_choice')
    expect(entryKey(null, null, null)).toBe('::')
    expect(dominantType(pattern())).toBe('single_choice')
    expect(dominantType(pattern({ question_type_counts: {} }))).toBeNull()
    expect(patternKey(pattern())).toBe('10:栈:single_choice')
  })

  it('matches only active book entries for the same key', () => {
    const target = pattern()
    expect(bookHasPattern(target, [entry()])).toBe(true)
    expect(bookHasPattern(target, [entry({ status: 'resolved' })])).toBe(false)
    expect(bookHasPattern(target, [entry({ question_type: 'fill_blank' })])).toBe(false)
  })

  it('describes type chips in the same order as the response', () => {
    expect(typeChips(pattern())).toBe('单选 2 · 填空 1')
  })

  it('keeps the existing practice route and page size', () => {
    expect(PATTERN_PAGE_SIZE).toBe(24)
    expect(practiceLocation(pattern())).toEqual({
      path: '/student/practice/panel',
      query: { mode: 'flow', module: '1', names: '栈' },
    })
    expect(practiceLocation(pattern({ node_name: null }))).toBeNull()
  })
})
