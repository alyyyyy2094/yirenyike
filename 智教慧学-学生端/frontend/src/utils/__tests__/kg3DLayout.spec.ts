import { describe, expect, it } from 'vitest'
import { buildKnowledgeUniverse, universeChapters } from '../kg3DLayout'
import type { GraphData } from '@/api/knowledge'

describe('三维总览展示数据', () => {
  it('保留身份与所有有效关系，多父和孤立节点不漏画，布局稳定且不修改原数据', () => {
    const data = { nodes: [
      { id: 'root', name: '数据结构', type: 'Chapter' },
      { id: 'a', name: '第1章', type: 'Chapter' },
      { id: 'b', name: '第2章', type: 'Chapter' },
      { id: 'shared', name: '栈', type: 'Concept' },
      { id: 'orphan', name: '未挂接', type: 'Concept' },
    ], edges: [
      { source: 'root', target: 'a', relationship_name: '包含' },
      { source: 'root', target: 'b', relationship_name: '包含' },
      { source: 'a', target: 'shared', relationship_name: '包含' },
      { source: 'b', target: 'shared', relationship_name: '包含' },
      { source: 'shared', target: 'orphan', relationship_name: '依赖' },
    ], stats: {} } as GraphData
    const before = JSON.stringify(data)
    const first = buildKnowledgeUniverse(data), second = buildKnowledgeUniverse(data)
    expect(first.nodes.map(n => n.id).sort()).toEqual(data.nodes.map(n => n.id).sort())
    expect(first.links).toEqual(data.edges)
    expect(first).toEqual(second)
    expect(first.nodes.every(n => [n.x, n.y, n.z].every(Number.isFinite))).toBe(true)
    expect(JSON.stringify(data)).toBe(before)
    const selected = { ...data, nodes: data.nodes.filter(n => n.id === 'shared'), edges: [] }
    const reduced = buildKnowledgeUniverse(selected, data).nodes[0]
    const original = first.nodes.find(n => n.id === 'shared')!
    expect([reduced.group, reduced.x, reduced.y, reduced.z]).toEqual([original.group, original.x, original.y, original.z])
    expect(universeChapters(data).slice(0, 2).map(c => c.name)).toEqual(['第1章', '第2章'])
    expect(universeChapters(data)[reduced.group].id).toBe('a')
  })
  it('空图不会生成假节点或关系', () => {
    expect(buildKnowledgeUniverse({ nodes: [], edges: [], stats: { total_nodes: 0, total_edges: 0, node_types: {} } })).toEqual({ nodes: [], links: [] })
  })
  it('API节点顺序变化不移动章主球，知识点与主球中心留出空间', () => {
    const data = { nodes: [
      { id: 'point', name: '栈', type: 'Concept' },
      { id: 'chapter', name: '第1章', type: 'Chapter' },
      { id: 'root', name: '数据结构', type: 'Chapter' },
    ], edges: [
      { source: 'root', target: 'chapter', relationship_name: '包含' },
      { source: 'chapter', target: 'point', relationship_name: '包含' },
    ], stats: {} } as GraphData
    const first = buildKnowledgeUniverse(data)
    const second = buildKnowledgeUniverse({ ...data, nodes: [...data.nodes].reverse() })
    for (const node of first.nodes) {
      const other = second.nodes.find(n => n.id === node.id)!
      expect([node.x, node.y, node.z]).toEqual([other.x, other.y, other.z])
    }
    const chapter = first.nodes.find(n => n.id === 'chapter')!
    const point = first.nodes.find(n => n.id === 'point')!
    expect(Math.hypot(chapter.x - point.x, chapter.y - point.y, chapter.z - point.z)).toBeGreaterThan(36)
  })
})
