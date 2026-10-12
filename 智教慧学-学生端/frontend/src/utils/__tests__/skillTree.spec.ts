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

describe('computeSkillTreeLayout（M2 依赖分层拓扑布局）', () => {
  it('链式依赖按最长链分层：上游在上（y 更小），层数正确', () => {
    const data = graph(
      [node('a', '数组', null), node('b', '栈', null), node('c', '队列', null)],
      [edge('a', 'b'), edge('b', 'c')],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.layerCount).toBe(3)
    expect(layout.layerLabels.map(l => l.count)).toEqual([1, 1, 1])
    expect(layerOf(layout, 'a')).toBe(0)
    expect(layerOf(layout, 'b')).toBe(1)
    expect(layerOf(layout, 'c')).toBe(2)
    expect(layout.positions.get('a')!.y).toBeLessThan(layout.positions.get('b')!.y)
    expect(layout.positions.get('b')!.y).toBeLessThan(layout.positions.get('c')!.y)
  })

  it('无依赖节点全部第 0 层；菱形依赖取最长链（D 层 = C 层 + 1）', () => {
    const data = graph(
      [node('a', 'A', null), node('b', 'B', null), node('c', 'C', null), node('d', 'D', null), node('e', 'E', null)],
      [edge('a', 'c'), edge('b', 'c'), edge('c', 'd'), edge('a', 'e')],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layerOf(layout, 'a')).toBe(0)
    expect(layerOf(layout, 'b')).toBe(0)
    expect(layerOf(layout, 'c')).toBe(1)
    expect(layerOf(layout, 'd')).toBe(2) // a→c→d 最长链
    expect(layerOf(layout, 'e')).toBe(1) // a→e 短链不压低也不抬高
    expect(layout.layerCount).toBe(3)
  })

  it('前置环不死循环：环内节点由外部前置定层，环外后继正常 +1', () => {
    const data = graph(
      [node('x', 'X', null), node('y', 'Y', null), node('p', 'P', null), node('z', 'Z', null)],
      [edge('x', 'y'), edge('y', 'x'), edge('p', 'x'), edge('x', 'z')],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.positions.size).toBe(4)
    expect(layerOf(layout, 'x')).toBe(1) // p→x
    expect(layerOf(layout, 'y')).toBe(1) // 环内边 x→y 被打断，与 x 同层
    expect(layerOf(layout, 'z')).toBe(2) // x→z
  })

  it('自环跳过；"前提"边同口径；非依赖边（使用/包含）不参与分层', () => {
    const data = graph(
      [node('a', 'A', null), node('b', 'B', null), node('c', 'C', null), node('ch', '第1章', null, 'Chapter')],
      [edge('a', 'a'), edge('a', 'b', '前提'), edge('b', 'c', '使用'), edge('ch', 'a', '包含')],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.positions.has('ch')).toBe(false) // 章节不参与
    expect(layerOf(layout, 'a')).toBe(0)
    expect(layerOf(layout, 'b')).toBe(1)
    expect(layerOf(layout, 'c')).toBe(0) // "使用"边不参与分层
  })

  it('层内按章分组相邻（同章 x 邻近），未挂接排最后；坐标不重叠', () => {
    const mk = (id: string, name: string, chapter: string | null) => ({
      ...node(id, name, null),
      chapterName: chapter ?? undefined,
    })
    // 名字取拼音序确定的（阿 ā < 并 bīng < 甲 jiǎ）——zh-CN 组内按音序
    const data = graph(
      [mk('a1', '阿一', '第1章'), mk('a2', '并二', '第1章'), mk('b1', '甲一', '第2章'), mk('u', '孤儿', null)],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    const xs = new Map([...layout.positions].map(([id, p]) => [id, p.x]))
    // 章名 zh-CN 序：第1章 < 第2章 < 未挂接（\uFFFF 前缀恒最后）
    expect(xs.get('a1')!).toBeLessThan(xs.get('b1')!)
    expect(xs.get('b1')!).toBeLessThan(xs.get('u')!)
    // 同组内按名字音序：阿一 < 并二
    expect(xs.get('a1')!).toBeLessThan(xs.get('a2')!)
    // 同层 y 全同；坐标两两不同（无重叠）
    const ys = new Set([...layout.positions.values()].map(p => p.y))
    expect(ys.size).toBe(1)
    expect(new Set([...layout.positions.values()].map(p => `${p.x},${p.y}`)).size).toBe(4)
    expect(layout.layerCount).toBe(1)
    expect(layout.layerLabels[0].count).toBe(4)
  })

  it('同层超上限折行（行带多行），层间距正确累积', () => {
    const nodes = Array.from({ length: 20 }, (_, i) => node(`n${i}`, `点${i}`, null))
    const data = graph(nodes, [])
    const layout = computeSkillTreeLayout(data)
    expect(layout.layerCount).toBe(1)
    // 20 点 / 每行 8 → 3 行；行带 y 至少两种（折行生效）
    const ys = new Set([...layout.positions.values()].map(p => p.y))
    expect(ys.size).toBe(3)
    // 每行最多 8 个
    const perRow = new Map<number, number>()
    for (const p of layout.positions.values()) perRow.set(p.y, (perRow.get(p.y) || 0) + 1)
    expect(Math.max(...perRow.values())).toBeLessThanOrEqual(8)
  })

  it('空图/无知识点图返回零层，不抛错', () => {
    expect(computeSkillTreeLayout(graph([], [])).layerCount).toBe(0)
    const onlyChapter = graph([node('ch', '第1章', null, 'Chapter')], [])
    expect(computeSkillTreeLayout(onlyChapter).positions.size).toBe(0)
  })

  it('重复依赖边不产生重复前置（最长链分层幂等）', () => {
    const data = graph(
      [node('a', 'A', null), node('b', 'B', null), node('c', 'C', null)],
      [edge('a', 'b'), edge('a', 'b'), edge('b', 'c'), edge('a', 'c')],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layerOf(layout, 'c')).toBe(2)
    expect(layout.layerCount).toBe(3)
  })
})
