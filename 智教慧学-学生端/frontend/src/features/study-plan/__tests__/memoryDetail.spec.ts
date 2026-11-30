import { describe, expect, it } from 'vitest'
import type { LearningMemoryNode, MemoryAnchor } from '@/api/studyPlan'
import {
  coverageMethodText, coveragePercent, filterMemoryNodes, groupMemoryNodes,
  memoryAnchorLabel, memoryConfidenceLabels, memoryMethodLabel, memoryNodeEvidenceCount,
  memoryStatusLabels, memoryTypeLabels,
} from '../memoryDetail'

const anchors: MemoryAnchor[] = [
  {
    detail_key: 'quick_partition.full_trace', label: '快排完整划分推演',
    method: 'quick_partition', section_code: '8.3', micro_topic_id: '', description: '',
  },
  {
    detail_key: 'bfs.queue_state', label: 'BFS 队列状态',
    method: 'bfs', section_code: '6.3', micro_topic_id: '', description: '',
  },
]

function node(overrides: Partial<LearningMemoryNode> = {}): LearningMemoryNode {
  return {
    id: 'mem-1', node_type: 'evidence', claim: '快排划分出现偏差',
    source_ref: 'attempt:1', confidence: 'medium', anchor_level: 'checkpoint',
    section_uid: 'u-8.3', method: 'quick_partition',
    detail_key: 'quick_partition.full_trace', node_uid: null,
    evidence_refs: ['attempt:1', 'run:1'], valid_from: '2026-11-30T10:00:00',
    valid_to: null, status: 'active', supersedes_id: null,
    created_at: '2026-11-30T10:00:00', updated_at: '2026-11-30T10:00:00',
    ...overrides,
  }
}

describe('memory detail model', () => {
  it('maps labels used by the panel', () => {
    expect(memoryTypeLabels.evidence).toBe('证据')
    expect(memoryStatusLabels.superseded).toBe('已替代')
    expect(memoryConfidenceLabels.medium).toBe('中')
    expect(memoryMethodLabel('quick_partition')).toBe('快速排序')
    expect(memoryMethodLabel(null)).toBe('未标注方法')
    expect(memoryAnchorLabel('bfs.queue_state', anchors)).toBe('BFS 队列状态')
    expect(memoryAnchorLabel('unknown.key', anchors)).toBe('unknown.key')
    expect(memoryNodeEvidenceCount(node())).toBe(2)
  })

  it('filters by status, method and search text', () => {
    const nodes = [
      node(),
      node({ id: 'mem-2', status: 'superseded', claim: '旧结论' }),
      node({
        id: 'mem-3', method: 'bfs', detail_key: 'bfs.queue_state',
        section_uid: 'u-6.3', claim: 'BFS 重复入队',
      }),
    ]
    expect(filterMemoryNodes(nodes, anchors).map(item => item.id)).toEqual(['mem-1', 'mem-3'])
    expect(filterMemoryNodes(nodes, anchors, { status: 'all' }).map(item => item.id))
      .toEqual(['mem-1', 'mem-2', 'mem-3'])
    expect(filterMemoryNodes(nodes, anchors, { method: 'bfs' }).map(item => item.id))
      .toEqual(['mem-3'])
    expect(filterMemoryNodes(nodes, anchors, { query: '重复' }).map(item => item.id))
      .toEqual(['mem-3'])
    expect(filterMemoryNodes(nodes, anchors, { query: '快速排序' }).map(item => item.id))
      .toEqual(['mem-1'])
  })

  it('groups by method in stable order and sorts newest first', () => {
    const groups = groupMemoryNodes([
      node({ id: 'bfs-1', method: 'bfs', detail_key: 'bfs.queue_state', updated_at: '2026-11-29T10:00:00' }),
      node({ id: 'quick-1', updated_at: '2026-11-30T10:00:00' }),
      node({ id: 'quick-2', updated_at: '2026-12-01T10:00:00' }),
    ], anchors)
    expect(groups.map(item => item.method)).toEqual(['bfs', 'quick_partition'])
    expect(groups[0].label).toBe('BFS')
    expect(groups[1].items.map(item => item.id)).toEqual(['quick-2', 'quick-1'])
  })

  it('formats coverage', () => {
    expect(coveragePercent(null)).toBe('0%')
    expect(coveragePercent({
      course_id: 1, registry_version: 'v1', registered: 11, covered: 2, ratio: 0.1818,
      active_nodes: 3, by_method: [], items: [], boundary: '',
    })).toBe('18%')
    expect(coverageMethodText({ covered: 2, registered: 3 })).toBe('2/3')
  })
})
