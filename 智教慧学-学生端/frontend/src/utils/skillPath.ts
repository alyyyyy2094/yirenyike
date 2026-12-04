import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { fetchGraphData, fetchGraphList, type GraphData, type GraphNode, type KgGraphInfo } from '@/api/knowledge'
import { fetchCourses } from '@/api/practice'
import { computePrereqPath, type PrereqPath } from './skillTree'
import { STUDENT_KNOWLEDGE, STUDENT_PLAN, STUDENT_PRACTICE_PANEL } from '@/router/paths'

/** 路由只保留目标身份，不保存掌握度或完成状态；每次从现有服务重算。 */
export interface SkillPathGoal {
  graphId: number
  targetId: string
  targetUid?: string
}

export function readSkillPathGoal(query: LocationQuery): SkillPathGoal | null {
  const graphId = typeof query.graphId === 'string' ? Number(query.graphId) : NaN
  if (!Number.isSafeInteger(graphId) || graphId <= 0 || typeof query.skillTarget !== 'string' || !query.skillTarget) return null
  return { graphId, targetId: query.skillTarget,
    ...(typeof query.skillTargetUid === 'string' && query.skillTargetUid ? { targetUid: query.skillTargetUid } : {}) }
}

export function skillGoalQuery(goal: SkillPathGoal): LocationQueryRaw {
  return { graphId: String(goal.graphId), skillTarget: goal.targetId, ...(goal.targetUid ? { skillTargetUid: goal.targetUid } : {}) }
}

export function skillReturnRoute(goal: SkillPathGoal) {
  return { path: STUDENT_KNOWLEDGE, query: { ...skillGoalQuery(goal), view: 'skill' } }
}

export function skillPracticeRoute(goal: SkillPathGoal, courseId: number, node: GraphNode) {
  return { path: STUDENT_PRACTICE_PANEL, query: {
    ...skillGoalQuery(goal), mode: 'flow', module: String(courseId), names: node.name,
    skillNode: node.id, ...(node.uid ? { skillNodeUid: node.uid } : {}),
  } }
}

/** 链接仅保存身份；不携带解锁/达标结论，也不自动生成任务。 */
export function skillTaskRoute(goal: SkillPathGoal, courseId: number, node: GraphNode) {
  return { path: STUDENT_PLAN, query: { from_skill: '1', module: String(courseId),
    graphId: String(goal.graphId), skillTargetUid: goal.targetUid, skillNodeUid: node.uid } }
}

/** 返回前核对当前可见课程图和稳定UID，允许显示id改变，不借用同名新节点。 */
export async function loadSkillSourceReturn(source: { course_id: number; graph_id: number; target_uid: string },
  api = { fetchGraphList, fetchGraphData, fetchCourses }) {
  const [graphs, courses] = await Promise.all([api.fetchGraphList(), api.fetchCourses()])
  const bound = courses.filter(c => c.kg_id === source.graph_id)
  const graph = graphs.find(g => g.id === source.graph_id && g.status === 'completed')
  if (!graph || bound.length !== 1 || bound[0].course_id !== source.course_id) throw new Error('原目标课程或图谱已变化，暂不能恢复路径')
  const data = await api.fetchGraphData(graph.graph_name)
  const targets = data.nodes.filter(n => n.uid === source.target_uid && n.type !== 'Chapter')
  if (targets.length !== 1 || data.nodes.filter(n => n.name === targets[0]?.name).length !== 1) throw new Error('原目标已变化，暂不能恢复路径')
  return skillReturnRoute({ graphId: source.graph_id, targetId: targets[0].id, targetUid: source.target_uid })
}

export function resolveSkillPath(goal: SkillPathGoal, data: GraphData): { target: GraphNode; path: PrereqPath } {
  const target = data.nodes.find(n => n.id === goal.targetId && n.type !== 'Chapter')
  if (!target || (goal.targetUid && goal.targetUid !== target.uid)) throw new Error('目标知识点已变化，请返回技能树重新选择目标')
  const path = computePrereqPath(target.id, data.nodes, data.edges)
  const relevantIds = new Set(path.nodeIds)
  // 后端降级不合入 mastery 字段时，不能拿未知状态推荐下一站。
  if (data.nodes.some(n => relevantIds.has(n.id) && (n.mastery === undefined
    || (n.mastery !== null && (!Number.isFinite(n.mastery) || n.mastery < 0 || n.mastery > 1))))) {
    throw new Error('掌握度暂时无法读取，请重试')
  }
  return { target, path }
}

export interface SkillPathSnapshot {
  target: GraphNode
  current: GraphNode
  path: PrereqPath
  next: GraphNode | null
}

/** 必须核对图与课程绑定，再读带掌握度的图；查询失败不作通关判断。 */
export async function loadSkillPathSnapshot(
  goal: SkillPathGoal, courseId: number, currentId: string, currentUid?: string,
  api = { fetchGraphList, fetchGraphData, fetchCourses },
): Promise<SkillPathSnapshot> {
  const [graphs, courses]: [KgGraphInfo[], Awaited<ReturnType<typeof fetchCourses>>] = await Promise.all([api.fetchGraphList(), api.fetchCourses()])
  // 业务权威绑定在 courses.kg_id；kg_graphs.course_id 在存量图可能为空，不作回退猜测。
  const bound = courses.filter(c => c.kg_id === goal.graphId)
  const graph = graphs.find(g => g.id === goal.graphId && g.status === 'completed')
  if (!graph || bound.length !== 1 || bound[0].course_id !== courseId) throw new Error('课程绑定图谱已变化，请返回技能树重新选择目标')
  const data = await api.fetchGraphData(graph.graph_name)
  const { target, path } = resolveSkillPath(goal, data)
  const current = data.nodes.find(n => n.id === currentId && n.type !== 'Chapter')
  if (!current || (currentUid && current.uid !== currentUid)
    || data.nodes.filter(n => n.name === current.name && n.type !== 'Chapter').length !== 1) {
    throw new Error('当前站知识点已变化，请返回技能树重新选择目标')
  }
  // 不允许任意路由知识点冒充目标路径中的一站（已掌握站也保留在完整闭包中）。
  if (!path.nodeIds.includes(currentId)) {
    throw new Error('当前站不在可核验的目标路径中，请返回技能树重新选择')
  }
  return { target, current, path, next: path.stops[0]?.node ?? null }
}
