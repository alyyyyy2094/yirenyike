/**
 * kgHierarchy 章树工具测试（node 环境，无 jsdom）。
 * 重点：collectChapterKpIds 防环——合并链路"语义挂载 + 笔记内包含"可造出章树环
 * （2026-10-12 实测：儿子-兄弟表示法实例 ↔ 儿子-兄弟表示法 互包，无防环的
 * 章归组递归在分类题库/做题记录上失控卡死渲染）。
 */
import { describe, expect, it } from 'vitest'
import { parseHierarchy, collectChapterKpIds } from '../kgHierarchy'
import type { GraphData, GraphEdge, GraphNode } from '@/api/knowledge'

function node(id: string, name: string, type = 'Concept'): GraphNode {
  return { id, name, type, description: '', degree: 1, mastery: null }
}

function edge(source: string, target: string, rel = '包含'): GraphEdge {
  return { source, target, relationship_name: rel }
}

function graph(nodes: GraphNode[], edges: GraphEdge[]): GraphData {
  return { nodes, edges, stats: { total_nodes: nodes.length, total_edges: edges.length, node_types: {} } }
}

describe('collectChapterKpIds', () => {
  const build = (nodes: GraphNode[], edges: GraphEdge[]) => parseHierarchy(graph(nodes, edges))

  it('正常章树：收集本章 + 子章整棵子树的知识点 id', () => {
    const h = build(
      [
        node('ch1', '第1章', 'Chapter'), node('sec', '1.1 小节', 'Chapter'),
        node('k1', '概念甲'), node('k2', '概念乙'), node('k3', '概念丙'),
      ],
      [edge('ch1', 'sec'), edge('ch1', 'k1'), edge('sec', 'k2'), edge('sec', 'k3')],
    )
    const ids = collectChapterKpIds(h, 'ch1')
    expect([...ids].sort()).toEqual(['k1', 'k2', 'k3'])
  })

  it('章树出现环（两章互包）时正常终止，环上章的知识点各收集一次不重复', () => {
    const h = build(
      [
        node('note', '笔记章', 'Chapter'), node('base', '基准章', 'Chapter'),
        node('k1', '笔记知识点'), node('k2', '基准知识点'),
      ],
      [edge('note', 'base'), edge('base', 'note'), edge('note', 'k1'), edge('base', 'k2')],
    )
    const ids = collectChapterKpIds(h, 'note')
    expect([...ids].sort()).toEqual(['k1', 'k2'])
    // 从另一端收集同样终止且不重不漏
    const ids2 = collectChapterKpIds(h, 'base')
    expect([...ids2].sort()).toEqual(['k1', 'k2'])
  })

  it('多父章（并集语义）从任一父章收集均含共享知识点', () => {
    const h = build(
      [
        node('c1', '第1章', 'Chapter'), node('c2', '第2章', 'Chapter'),
        node('shared', '共享子章', 'Chapter'), node('sk', '共享点'),
      ],
      [edge('c1', 'shared'), edge('c2', 'shared'), edge('shared', 'sk')],
    )
    expect([...collectChapterKpIds(h, 'c1')]).toEqual(['sk'])
    expect([...collectChapterKpIds(h, 'c2')]).toEqual(['sk'])
  })

  it('空章返回空集', () => {
    const h = build([node('ch', '空章', 'Chapter')], [])
    expect(collectChapterKpIds(h, 'ch').size).toBe(0)
  })
})
