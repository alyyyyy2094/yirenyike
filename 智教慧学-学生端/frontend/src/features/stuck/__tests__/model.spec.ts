import { describe, expect, it } from 'vitest'
import type { StuckPointItem } from '@/api/consolidation'
import {
  concentratedStuckGroups, groupStuckPoints, maxStuckGroupSize, openStuckCount,
  parseFocusedId, remainingStuckGroups, resolvedStuckCount, stuckNodeCount,
  stuckRedoLocation, visibleStuckGroups,
} from '../model'

function stuck(overrides: Partial<StuckPointItem> = {}): StuckPointItem {
  return {
    id: 1,
    kg_node_name: '栈',
    kg_id: 10,
    description: '入栈顺序记反了',
    evidence: '两题同类错误',
    status: 'open',
    source: 'chat',
    created_at: '2026-12-04T08:00:00Z',
    ...overrides,
  }
}

describe('stuck grouping', () => {
  it('groups by graph node, keeps the fallback node and sorts by open count', () => {
    const groups = groupStuckPoints([
      stuck({ id: 1, kg_node_name: '栈', status: 'open' }),
      stuck({ id: 2, kg_node_name: '栈', status: 'resolved' }),
      stuck({ id: 3, kg_node_name: '队列', status: 'open' }),
      stuck({ id: 4, kg_node_name: null, kg_id: null, status: 'open' }),
    ], { onlyOpen: false, keyword: '', focusedId: null })

    expect(groups.map(group => [group.node, group.items.length])).toEqual([
      ['栈', 2], ['队列', 1], ['未挂接知识点', 1],
    ])
  })

  it('filters unresolved but keeps the focused card visible', () => {
    const groups = groupStuckPoints([
      stuck({ id: 1, status: 'resolved' }),
      stuck({ id: 2, status: 'resolved', kg_node_name: '队列' }),
    ], { onlyOpen: true, keyword: '', focusedId: 2 })
    expect(groups.map(group => group.node)).toEqual(['队列'])
  })

  it('searches node, description and evidence', () => {
    const items = [
      stuck({ id: 1, kg_node_name: '栈', description: '入栈顺序', evidence: null }),
      stuck({ id: 2, kg_node_name: '队列', description: '循环队列判满', evidence: 'rear+1' }),
    ]
    expect(groupStuckPoints(items, { onlyOpen: false, keyword: '栈', focusedId: null })).toHaveLength(1)
    expect(groupStuckPoints(items, { onlyOpen: false, keyword: '判满', focusedId: null })[0].node).toBe('队列')
    expect(groupStuckPoints(items, { onlyOpen: false, keyword: 'rear', focusedId: null })[0].node).toBe('队列')
  })

  it('adds a focused later group while keeping the normal page', () => {
    const groups = groupStuckPoints([
      stuck({ id: 1, kg_node_name: 'A' }),
      stuck({ id: 2, kg_node_name: 'B' }),
      stuck({ id: 3, kg_node_name: 'C' }),
    ], { onlyOpen: false, keyword: '', focusedId: 3 })
    expect(visibleStuckGroups(groups, 2, null).map(group => group.node)).toEqual(['A', 'B'])
    expect(visibleStuckGroups(groups, 2, 3).map(group => group.node)).toEqual(['C', 'A', 'B'])
    expect(remainingStuckGroups(groups, visibleStuckGroups(groups, 2, 3))).toBe(0)
  })

  it('counts overview, concentration and max group size', () => {
    const items = [
      stuck({ id: 1, status: 'open' }),
      stuck({ id: 2, status: 'resolved' }),
      stuck({ id: 3, kg_node_name: '队列', status: 'open' }),
    ]
    const groups = groupStuckPoints(items, { onlyOpen: false, keyword: '', focusedId: null })
    expect(openStuckCount(items)).toBe(2)
    expect(resolvedStuckCount(items)).toBe(1)
    expect(stuckNodeCount(items)).toBe(2)
    expect(concentratedStuckGroups(groups).map(group => group.node)).toEqual(['栈'])
    expect(maxStuckGroupSize(groups)).toBe(2)
  })

  it('parses safe focus ids and builds the redo route', () => {
    expect(parseFocusedId('12')).toBe(12)
    expect(parseFocusedId('0')).toBeNull()
    expect(parseFocusedId('1.2')).toBeNull()
    expect(parseFocusedId(12)).toBeNull()
    expect(stuckRedoLocation(stuck(), [7, 8])).toEqual({
      path: '/student/practice/panel',
      query: { module: '10', idList: '7,8', randomIndex: '0' },
    })
    expect(stuckRedoLocation(stuck({ kg_id: null }), [7]).query?.module).toBe('1')
  })
})
