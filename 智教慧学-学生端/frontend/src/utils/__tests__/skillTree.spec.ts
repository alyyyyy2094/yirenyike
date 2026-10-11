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
  type SkillNodeState,
} from '../skillTree'
import type { GraphEdge, GraphNode } from '@/api/knowledge'

function node(id: string, name: string, mastery: number | null, type = 'Concept'): GraphNode {
  return { id, name, type, description: '', degree: 1, mastery }
}

function edge(source: string, target: string, rel = '依赖'): GraphEdge {
  return { source, target, relationship_name: rel }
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
