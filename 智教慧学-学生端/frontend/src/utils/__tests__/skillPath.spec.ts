import { describe, expect, it, vi } from 'vitest'
import { loadSkillPathSnapshot, loadSkillSourceReturn, readSkillPathGoal, resolveSkillPath, skillPracticeRoute, skillReturnRoute, skillTaskRoute } from '../skillPath'
import type { GraphData, GraphNode, KgGraphInfo } from '@/api/knowledge'

const goal = { graphId: 7, targetId: 'target', targetUid: 'stable-target' }
const node = (id: string, mastery: number | null): GraphNode => ({ id, uid: `stable-${id}`, name: id, type: 'Concept', description: '', degree: 1, mastery })
const graph = (): GraphData => ({ nodes: [node('base', 0.4), node('target', null)], edges: [{ source: 'base', target: 'target', relationship_name: '依赖' }], stats: { total_nodes: 2, total_edges: 1, node_types: {} } })
const info = { id: 7, graph_name: 'test', course_id: 3, status: 'completed' } as KgGraphInfo
const bindings = { fetchCourses: async () => [{ course_id: 3, course_name: '数据结构', kg_id: 7, created_at: '', updated_at: '' }] }

describe('目标路径身份与权威进度', () => {
  it('持续任务链接区分原目标与当前站，不携带达标状态', () => {
    expect(skillTaskRoute(goal, 3, node('base', 0.4))).toEqual({ path: '/student/plan', query: {
      from_skill: '1', module: '3', graphId: '7', skillTargetUid: 'stable-target', skillNodeUid: 'stable-base',
    } })
  })
  it('来源返回按当前UID重新定位显示id，课程换绑或同名UID替换时拒绝', async () => {
    const data = graph()
    const source = { course_id: 3, graph_id: 7, target_uid: 'stable-target' }
    const api = { ...bindings, fetchGraphList: async () => [info], fetchGraphData: vi.fn(async () => data) }
    data.nodes[1].id = 'changed-display-id'
    expect((await loadSkillSourceReturn(source, api)).query).toMatchObject({ skillTarget: 'changed-display-id' })
    data.nodes[1].uid = 'different-identity'
    await expect(loadSkillSourceReturn(source, api)).rejects.toThrow('原目标已变化')
    await expect(loadSkillSourceReturn(source, { ...api, fetchGraphList: async () => [] })).rejects.toThrow('图谱已变化')
    await expect(loadSkillSourceReturn({ ...source, course_id: 99 }, api)).rejects.toThrow('课程或图谱已变化')
  })
  it('只传递目标与站点身份，不携带完成状态，返回始终是技能树', () => {
    const practice = skillPracticeRoute(goal, 3, node('base', 0.4))
    expect(practice.query).toMatchObject({ mode: 'flow', module: '3', names: 'base', skillNode: 'base' })
    expect(readSkillPathGoal(practice.query)).toEqual(goal)
    expect(skillReturnRoute(goal)).toEqual({ path: '/student/knowledge', query: { graphId: '7', skillTarget: 'target', skillTargetUid: 'stable-target', view: 'skill' } })
    expect(readSkillPathGoal({ graphId: ['7'], skillTarget: 'target' })).toBeNull()
    expect(readSkillPathGoal({ graphId: '-1', skillTarget: 'target' })).toBeNull()
  })

  it('先核对课程绑定，换绑时不读取旧图或借用同名节点', async () => {
    const api = { ...bindings, fetchCourses: async () => [{ course_id: 3, course_name: '数据结构', kg_id: 9, created_at: '', updated_at: '' }], fetchGraphList: vi.fn(async () => [info]), fetchGraphData: vi.fn(async () => graph()) }
    await expect(loadSkillPathSnapshot(goal, 3, 'base', undefined, api)).rejects.toThrow('绑定图谱已变化')
    expect(api.fetchGraphData).not.toHaveBeenCalled()
  })

  it('每次读取服务器最新进度，单次答对不直接标记完成', async () => {
    const data = graph()
    const api = { ...bindings, fetchGraphList: vi.fn(async () => [{ ...info, course_id: null }]), fetchGraphData: vi.fn(async () => data) }
    expect((await loadSkillPathSnapshot(goal, 3, 'base', 'stable-base', api)).next?.id).toBe('base')
    data.nodes[0].mastery = 0.7
    expect((await loadSkillPathSnapshot(goal, 3, 'base', 'stable-base', api)).next?.id).toBe('target')
    data.nodes[1].mastery = 0.7
    expect((await loadSkillPathSnapshot(goal, 3, 'target', 'stable-target', api)).next).toBeNull()
    expect(api.fetchGraphData).toHaveBeenCalledTimes(3)
  })

  it('目标或当前站UID变化、同名歧义及不在路径中的站拒绝推进', async () => {
    const data = graph()
    const api = { ...bindings, fetchGraphList: async () => [info], fetchGraphData: async () => data }
    await expect(loadSkillPathSnapshot({ ...goal, targetUid: 'old' }, 3, 'base', undefined, api)).rejects.toThrow('目标知识点已变化')
    await expect(loadSkillPathSnapshot(goal, 3, 'base', 'old', api)).rejects.toThrow('当前站知识点已变化')
    data.nodes.push(node('unrelated', 0))
    await expect(loadSkillPathSnapshot(goal, 3, 'unrelated', undefined, api)).rejects.toThrow('当前站不在')
    data.nodes.push({ ...node('duplicate', 0.9), name: 'base' })
    await expect(loadSkillPathSnapshot(goal, 3, 'base', undefined, api)).rejects.toThrow('当前站知识点已变化')
  })

  it('读取失败、缺掌握度或非法值不伪装达标；null明确表示未学', async () => {
    const data = graph()
    expect(resolveSkillPath(goal, data).path.stops[0].node.id).toBe('base')
    for (const bad of [undefined, NaN, Infinity, -1, 2]) {
      data.nodes[0].mastery = bad
      expect(() => resolveSkillPath(goal, data)).toThrow('掌握度暂时无法读取')
    }
    await expect(loadSkillPathSnapshot(goal, 3, 'base', undefined, { ...bindings, fetchGraphList: async () => { throw new Error('服务中断') }, fetchGraphData: async () => graph() })).rejects.toThrow('服务中断')
  })

  it('超过展示上限的后续站仍可核验，截断不提前放行目标', async () => {
    const data: GraphData = { nodes: Array.from({ length: 51 }, (_, i) => node(`n${i}`, i < 45 ? 0.8 : null)), edges: Array.from({ length: 50 }, (_, i) => ({ source: `n${i}`, target: `n${i + 1}`, relationship_name: '依赖' })), stats: { total_nodes: 51, total_edges: 50, node_types: {} } }
    const s = await loadSkillPathSnapshot({ graphId: 7, targetId: 'n50' }, 3, 'n45', undefined, { ...bindings, fetchGraphList: async () => [info], fetchGraphData: async () => data })
    expect(s.next?.id).toBe('n45')
    expect(s.path.total).toBe(51)
  })
})
