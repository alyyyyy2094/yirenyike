/**
 * 技能树状态机纯函数测试（node 环境，无 jsdom）。
 * 口径锁定：解锁线 0.7 与染色绿档同线；依赖/前提边 source=前置→target=依赖方；
 * 锁定只作用于未学节点；前置环宁解锁勿假锁；自环跳过；章节节点不参与。
 */
import { describe, expect, it } from 'vitest'
import {
  computeSkillStates,
  skillStateSummary,
  unlockedUnlearned,
  computeSkillTreeLayout,
  chapterOrderOf,
  type SkillNodeState,
} from '../skillTree'
import type { GraphData, GraphEdge, GraphNode } from '@/api/knowledge'

function node(id: string, name: string, mastery: number | null, type = 'Concept'): GraphNode {
  return { id, name, type, description: '', degree: 1, mastery }
}

function edge(source: string, target: string, rel = '依赖'): GraphEdge {
  return { source, target, relationship_name: rel }
}

function graph(nodes: GraphNode[], edges: GraphEdge[]): GraphData {
  return {
    nodes,
    edges,
    stats: {
      total_nodes: nodes.length,
      total_edges: edges.length,
      node_types: {},
    },
  }
}

const layerOf = (layout: ReturnType<typeof computeSkillTreeLayout>, id: string) => {
  // 同层节点 y 相同：以 y 反推层（布局输出只有坐标）
  const y = layout.positions.get(id)!.y
  return [...new Set([...layout.positions.values()].map(p => p.y))].sort((a, b) => a - b).indexOf(y)
}

const stateOf = (states: Map<string, { state: SkillNodeState; missing: string[] }>, id: string) =>
  states.get(id)!.state

describe('computeSkillStates', () => {
  it('前置未达标 → 锁定，且 missing 记录前置名', () => {
    const nodes = [node('a', '数组', 0.9), node('b', '栈', null), node('c', '队列', null)]
    const edges = [edge('a', 'b'), edge('b', 'c')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'b')).toBe('unlocked') // 前置 a 已 0.9 ≥ 0.7
    expect(stateOf(states, 'c')).toBe('locked') // 前置 b 未学
    expect(states.get('c')!.missing).toEqual(['栈'])
  })

  it('解锁线与绿档同线（0.7）：0.69 锁 / 0.70 解', () => {
    const nodes = [node('a', '前置', 0.69), node('b', '后继', null), node('a2', '前置2', 0.7), node('b2', '后继2', null)]
    const edges = [edge('a', 'b'), edge('a2', 'b2')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'b')).toBe('locked')
    expect(stateOf(states, 'b2')).toBe('unlocked')
  })

  it('进行中/已掌握不被锁（锁定只作用于未学节点）', () => {
    const nodes = [node('a', '前置', null), node('b', '在学', 0.3), node('c', '已会', 0.8)]
    const edges = [edge('a', 'b'), edge('a', 'c')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'b')).toBe('learning')
    expect(stateOf(states, 'c')).toBe('mastered')
  })

  it('前置环宁解锁勿假锁（环内未学节点不锁，可先练）', () => {
    const nodes = [node('x', 'X', null), node('y', 'Y', null), node('z', 'Z', null)]
    const edges = [edge('x', 'y'), edge('y', 'x'), edge('x', 'z')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'x')).toBe('unlocked')
    expect(stateOf(states, 'y')).toBe('unlocked')
    // 环外后继仍由真实掌握度决定（环内未掌握 → z 锁定）
    expect(stateOf(states, 'z')).toBe('locked')
  })

  it('自环边跳过，不把自己锁死', () => {
    const nodes = [node('a', '自引用', null)]
    const edges = [edge('a', 'a')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'a')).toBe('unlocked')
  })

  it('章节节点不参与四态；"前提"边与"依赖"同口径', () => {
    const nodes = [
      node('ch', '第3章', null, 'Chapter'),
      node('a', '前置点', 0.8),
      node('b', '后继点', null),
    ]
    const edges = [edge('a', 'b', '前提')]
    const states = computeSkillStates(nodes, edges)
    expect(states.has('ch')).toBe(false)
    expect(stateOf(states, 'b')).toBe('unlocked')
  })

  it('关系名两侧空白容忍（与前置链路同款 trim）', () => {
    const nodes = [node('a', '前置', null), node('b', '后继', null)]
    const edges = [edge('a', 'b', ' 依赖 ')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'b')).toBe('locked')
  })
})

describe('unlockedUnlearned / skillStateSummary', () => {
  it('可学清单只含 unlocked，中文名序稳定', () => {
    const nodes = [
      node('a', '队列', 0.9),
      node('b', '栈', null),
      node('c', '二叉树', null),
      node('d', '哈希表', 0.2),
      node('e', 'AVL', null),
    ]
    const edges = [edge('b', 'e')] // AVL 前置"栈"未学 → 锁定
    const states = computeSkillStates(nodes, edges)
    const list = unlockedUnlearned(states, nodes)
    expect(list.map((n) => n.name)).toEqual(['二叉树', '栈']) // zh-CN 音序：二<栈
    const summary = skillStateSummary(states)
    expect(summary).toEqual({ locked: 1, unlocked: 2, learning: 1, mastered: 1 })
  })
})

describe('computeSkillTreeLayout（M2 章序锚定布局，2026-10-12 拍板修订）', () => {
  const chNode = (id: string, name: string, chapter: string | null) => ({
    ...node(id, name, null),
    chapterName: chapter ?? undefined,
  })

  it('按「第N章」编号分层：第1章在上，第2章在下，层号随章序递增', () => {
    const data = graph(
      [chNode('a', '数据元素', '第1章 绪论'), chNode('b', '顺序表', '第2章 线性表'), chNode('c', '栈', '第3章 栈和队列')],
      [], // 零依赖边——层深不再由依赖链决定
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.layerCount).toBe(3)
    expect(layerOf(layout, 'a')).toBe(0)
    expect(layerOf(layout, 'b')).toBe(1)
    expect(layerOf(layout, 'c')).toBe(2)
    expect(layout.layerLabels.map(l => l.count)).toEqual([1, 1, 1])
  })

  it('无编号章（笔记/结语）排在编号章之后，同按名字序稳定', () => {
    const data = graph(
      [
        chNode('n1', '笔记甲', '我的排序笔记'),
        chNode('n2', '笔记乙', '结语：数据结构的知识脉络'),
        chNode('c8', '第八章概念', '第8章 排序'),
      ],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.layerCount).toBe(3)
    expect(layerOf(layout, 'c8')).toBe(0) // 第8章编号章在前
    expect(layerOf(layout, 'n2')).toBe(1) // 无编号章靠后（名字序：结语 jié < 我的 wǒ）
    expect(layerOf(layout, 'n1')).toBe(2)
  })

  it('未挂接章的知识点恒排最后', () => {
    const data = graph(
      [chNode('u', '孤儿点', null), chNode('a', '第一章点', '第1章 绪论')],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layerOf(layout, 'a')).toBe(0)
    expect(layerOf(layout, 'u')).toBe(1)
    expect(layout.layerLabels[1].title).toContain('未挂接知识点')
  })

  it('层内同章按名字音序网格排布；同章知识点同一层', () => {
    const data = graph(
      [chNode('a', '阿一', '第1章 绪论'), chNode('b', '波二', '第1章 绪论'), chNode('c', '次三', '第1章 绪论')],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.layerCount).toBe(1)
    const xs = new Map([...layout.positions].map(([id, p]) => [id, p.x]))
    expect(xs.get('a')!).toBeLessThan(xs.get('b')!)
    expect(xs.get('b')!).toBeLessThan(xs.get('c')!)
    const ys = new Set([...layout.positions.values()].map(p => p.y))
    expect(ys.size).toBe(1)
    expect(layout.layerLabels[0].title).toBe('第1章 绪论 · 3 点')
  })

  it('超过列上限折行（层带多行）；跨章依赖边不影响层深（解锁判定另算）', () => {
    const nodes = Array.from({ length: 20 }, (_, i) => chNode(`n${i}`, `点${i}`, '第1章 绪论'))
    const data = graph(nodes, [edge(nodes[0].id, nodes[19].id)])
    const layout = computeSkillTreeLayout(data)
    expect(layout.layerCount).toBe(1)
    const ys = new Set([...layout.positions.values()].map(p => p.y))
    expect(ys.size).toBe(3) // 20 / 8 列 → 3 行
  })

  it('层标签 y 位于行带首行；章节点不参与布局；空图零层', () => {
    const data = graph(
      [node('ch', '第1章', null, 'Chapter'), chNode('a', '阿一', '第1章 绪论')],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.positions.has('ch')).toBe(false)
    expect(layout.layerCount).toBe(1)
    expect(computeSkillTreeLayout(graph([], [])).layerCount).toBe(0)
    const labelY = layout.layerLabels[0].y
    expect(layout.positions.get('a')!.y).toBeGreaterThan(labelY - 1) // 首行中心与标签同带
  })

  it('chapterOrderOf：编号提取与无编号兜底', () => {
    expect(chapterOrderOf('第3章 栈和队列')).toBe(3)
    expect(chapterOrderOf('第12章 陶汰')).toBe(12)
    expect(chapterOrderOf('结语：数据结构的知识脉络')).toBe(Number.MAX_SAFE_INTEGER)
    expect(chapterOrderOf('哈希冲突处理笔记')).toBe(Number.MAX_SAFE_INTEGER)
  })
})
