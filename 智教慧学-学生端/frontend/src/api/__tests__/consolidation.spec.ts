import { describe, expect, it } from 'vitest'
import type { CardSkipItem } from '@/api/consolidation'

describe('CardSkipItem reason', () => {
  it('包含 ambiguous_or_missing_node 且旧取值保持兼容', () => {
    const items: CardSkipItem[] = [
      { kg_node_name: '广度优先搜索', reason: 'ambiguous_or_missing_node' },
      { kg_node_name: '栈', reason: 'not_in_graph' },
      { kg_node_name: '队列', reason: 'exists' },
      { kg_node_name: '树', reason: 'identity_conflict' },
    ]
    expect(items.map(item => item.reason)).toEqual([
      'ambiguous_or_missing_node', 'not_in_graph', 'exists', 'identity_conflict',
    ])
  })
})
