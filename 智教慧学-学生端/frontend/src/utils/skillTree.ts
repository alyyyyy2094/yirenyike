/**
 * 技能树闯关地图状态机（纯函数零副作用）—— docs/plans/智教慧学-技能树-依赖解锁闯关地图.md
 *
 * 口径（立项拍板 2026-10-11）：
 * - 解锁线与掌握度染色绿档同线（≥0.7），不发明第二套阈值；
 * - "依赖/前提"边方向：source=前置 → target=依赖方（与写入端 prompt、前置链路点亮同口径）；
 * - 锁定只作用于未学节点（mastery==null）——进行中/已掌握不被锁（已在学不堵死）；
 * - 环防御宁松勿紧：前置环上的节点一律不锁（假锁定会堵死学习路径，环内可先练）；
 * - 自环边防御性跳过（图数据读接口不过滤自环，极旧数据可能出现）；
 * - 章/节聚合节点不参与四态（章掌握度是聚合值，当门槛会"一章没学完全锁死"）。
 */
import type { GraphNode, GraphEdge } from '@/api/knowledge'

export const UNLOCK_BAR = 0.7
export const PREREQ_RELATIONS = new Set(['依赖', '前提'])

export type SkillNodeState = 'locked' | 'unlocked' | 'learning' | 'mastered'

export interface SkillState {
  state: SkillNodeState
  /** locked 时的未达标前置知识点名（界面展示"先学 X"） */
  missing: string[]
}

/** 前置环检测：能沿前置边回到自身的节点集合（图规模百级，O(V·E) 可接受） */
function findCycleNodes(prereqs: Map<string, string[]>): Set<string> {
  const cyclic = new Set<string>()
  for (const start of prereqs.keys()) {
    const stack = [...(prereqs.get(start) || [])]
    const seen = new Set<string>()
    while (stack.length) {
      const cur = stack.pop() as string
      if (cur === start) {
        cyclic.add(start)
        break
      }
      if (seen.has(cur)) continue
      seen.add(cur)
      for (const nxt of prereqs.get(cur) || []) stack.push(nxt)
    }
  }
  return cyclic
}

/**
 * 计算全图知识点四态：locked / unlocked（已解锁未学）/ learning（进行中）/ mastered。
 * 返回按节点 id 索引的状态表（不含章节节点）。
 */
export function computeSkillStates(nodes: GraphNode[], edges: GraphEdge[]): Map<string, SkillState> {
  const nodeById = new Map(nodes.map((n) => [n.id, n]))
  const prereqIds = new Map<string, string[]>()
  for (const e of edges) {
    const rel = (e.relationship_name || '').trim()
    if (!PREREQ_RELATIONS.has(rel)) continue
    if (e.source === e.target) continue
    if (!nodeById.has(e.source) || !nodeById.has(e.target)) continue
    const arr = prereqIds.get(e.target) || []
    arr.push(e.source)
    prereqIds.set(e.target, arr)
  }
  const cyclic = findCycleNodes(prereqIds)

  const states = new Map<string, SkillState>()
  for (const node of nodes) {
    if (node.type === 'Chapter') continue
    const m = node.mastery
    let state: SkillNodeState
    const missing: string[] = []
    if (m != null && m >= UNLOCK_BAR) {
      state = 'mastered'
    } else if (m != null) {
      state = 'learning'
    } else {
      for (const pid of prereqIds.get(node.id) || []) {
        const p = nodeById.get(pid)
        if (!p || p.mastery == null || p.mastery < UNLOCK_BAR) missing.push(p?.name || pid)
      }
      if (missing.length && !cyclic.has(node.id)) state = 'locked'
      else state = 'unlocked'
    }
    states.set(node.id, { state, missing })
  }
  return states
}

/** 可学清单：已解锁未学的知识点（"现在可以学什么"），按中文名序稳定输出 */
export function unlockedUnlearned(states: Map<string, SkillState>, nodes: GraphNode[]): GraphNode[] {
  return nodes
    .filter((n) => states.get(n.id)?.state === 'unlocked')
    .sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'))
}

/** 四态计数（侧栏摘要用） */
export function skillStateSummary(states: Map<string, SkillState>): Record<SkillNodeState, number> {
  const summary: Record<SkillNodeState, number> = { locked: 0, unlocked: 0, learning: 0, mastered: 0 }
  for (const s of states.values()) summary[s.state] += 1
  return summary
}
