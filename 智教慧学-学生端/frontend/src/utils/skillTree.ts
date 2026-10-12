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
import type { GraphData, GraphEdge, GraphNode } from '@/api/knowledge'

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

// ── M2 专属拓扑布局（docs/plans/智教慧学-技能树-依赖解锁闯关地图.md 拍板：依赖分层为底）────

export interface SkillTreeLayout {
  /** nodeId → 画布坐标（y 随层号向下增大），配合 ECharts graph layout:'none' 渲染 */
  positions: Map<string, { x: number; y: number }>
  /** 层数（=最大 layer + 1） */
  layerCount: number
  /** 每层标签锚点：行带首行中心的 y 与该层节点数（KG2D 据此画"第 N 层"伪节点） */
  layerLabels: Array<{ y: number; count: number }>
}

// 格子 ≥ 最大球径 70 + 球下名字两行；同层章组横向排布，层间留依赖边走线空间
const CELL_W = 116
const CELL_H = 132
const MAX_COLS = 8
const GROUP_GAP_X = 56
const LAYER_GAP_Y = 64
/** 层标签伪节点相对行带左缘的 x 偏移（KG2D 消费） */
export const SKILL_LAYER_LABEL_OFFSET_X = 40

function pushUniqueStr(map: Map<string, string[]>, key: string, value: string) {
  const arr = map.get(key)
  if (arr) {
    if (!arr.includes(value)) arr.push(value)
  } else {
    map.set(key, [value])
  }
}

function pushUniqueList(map: Map<string, GraphNode[]>, key: string, node: GraphNode) {
  const arr = map.get(key)
  if (arr) {
    if (!arr.some(n => n.id === node.id)) arr.push(node)
  } else {
    map.set(key, [node])
  }
}

/**
 * 技能树专属拓扑布局：按"依赖/前提"最长链把知识点分层（上游在上、下游在下），
 * 层内按所属章分组（同章相邻——章归属由 KnowledgeExplore 注入节点 chapterName）、
 * 组内按名字序网格排布。章/节节点不参与布局。
 *
 * 环防御与四态同方向（宁松勿紧）：环内节点照常出现且**同环同层**——环节点沿环边
 * 归并成连通分量（收缩后必无环：环边两端皆环内，分量内部边不参与分层），分量层
 * = 外部（非环）前置最长链 + 1；环外后继照常在分量层之下。层内两两之间无依赖边
 * （有边则层号必差 ≥1），行内排序自由。
 */
export function computeSkillTreeLayout(data: GraphData): SkillTreeLayout {
  const nodes = data.nodes.filter(n => n.type !== 'Chapter')
  const nodeIds = new Set(nodes.map(n => n.id))

  const prereqs = new Map<string, string[]>()
  for (const e of data.edges) {
    const rel = (e.relationship_name || '').trim()
    if (!PREREQ_RELATIONS.has(rel)) continue
    if (e.source === e.target) continue
    if (!nodeIds.has(e.source) || !nodeIds.has(e.target)) continue
    pushUniqueStr(prereqs, e.target, e.source)
  }

  const cyclic = findCycleNodes(prereqs)

  // 环节点沿环边（两端皆环内的依赖边，无向）归并连通分量，分量内强制同层
  const compOf = new Map<string, number>()
  {
    const cycAdj = new Map<string, string[]>()
    for (const [target, sources] of prereqs) {
      for (const s of sources) {
        if (!cyclic.has(s) || !cyclic.has(target)) continue
        pushUniqueStr(cycAdj, s, target)
        pushUniqueStr(cycAdj, target, s)
      }
    }
    let comp = 0
    for (const id of cyclic) {
      if (compOf.has(id)) continue
      compOf.set(id, comp)
      const stack = [id]
      while (stack.length) {
        const cur = stack.pop() as string
        for (const nxt of cycAdj.get(cur) || []) {
          if (!compOf.has(nxt)) {
            compOf.set(nxt, comp)
            stack.push(nxt)
          }
        }
      }
      comp += 1
    }
  }

  // 分量的外部前置（非环节点前置——分量内部/跨分量的环边都不参与分层）
  const compPrereqs = new Map<number, string[]>()
  for (const [target, sources] of prereqs) {
    const comp = compOf.get(target)
    if (comp == null) continue
    for (const s of sources) {
      if (cyclic.has(s)) continue
      let arr = compPrereqs.get(comp)
      if (!arr) {
        arr = []
        compPrereqs.set(comp, arr)
      }
      if (!arr.includes(s)) arr.push(s)
    }
  }

  const layerOf = new Map<string, number>()
  const compLayer = new Map<number, number>()
  const visiting = new Set<string>()
  const measure = (id: string): number => {
    const memo = layerOf.get(id)
    if (memo != null) return memo
    const comp = compOf.get(id)
    if (comp != null) {
      const cached = compLayer.get(comp)
      if (cached != null) {
        layerOf.set(id, cached)
        return cached
      }
    }
    if (visiting.has(id)) return 0  // 防御兜底（分量收缩后理论不可达）
    visiting.add(id)
    let best = 0
    if (comp != null) {
      for (const p of compPrereqs.get(comp) || []) best = Math.max(best, measure(p) + 1)
    } else {
      // 环外节点的环内前置照常 +1（measure 命中分量层缓存，不会沿环死循环）
      for (const p of prereqs.get(id) || []) best = Math.max(best, measure(p) + 1)
    }
    visiting.delete(id)
    if (comp != null) compLayer.set(comp, best)
    layerOf.set(id, best)
    return best
  }
  for (const n of nodes) measure(n.id)

  // 层 → 章 → 节点（章序按名字稳定，"未挂接"恒排最后）
  const UNGROUPED = '\uFFFF未挂接知识点'
  const byLayer = new Map<number, Map<string, GraphNode[]>>()
  for (const n of nodes) {
    const layer = layerOf.get(n.id) || 0
    const byChapter = byLayer.get(layer) || new Map<string, GraphNode[]>()
    pushUniqueList(byChapter, n.chapterName || UNGROUPED, n)
    byLayer.set(layer, byChapter)
  }

  const positions = new Map<string, { x: number; y: number }>()
  const layerLabels: Array<{ y: number; count: number }> = []
  let yOffset = 0
  const layerCount = byLayer.size ? Math.max(...byLayer.keys()) + 1 : 0
  for (let layer = 0; layer < layerCount; layer += 1) {
    const byChapter = byLayer.get(layer) || new Map<string, GraphNode[]>()
    const groups = [...byChapter.entries()]
      .sort((a, b) => a[0].localeCompare(b[0], 'zh-CN'))
      .map(([chapter, list]) => [chapter, list.sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'))] as const)
    let xOffset = 0
    let bandRows = 1
    for (const [, list] of groups) {
      bandRows = Math.max(bandRows, Math.ceil(list.length / MAX_COLS))
      list.forEach((n, i) => {
        positions.set(n.id, {
          x: xOffset + (i % MAX_COLS) * CELL_W + CELL_W / 2,
          y: yOffset + Math.floor(i / MAX_COLS) * CELL_H + CELL_H / 2,
        })
      })
      xOffset += Math.min(MAX_COLS, list.length) * CELL_W + GROUP_GAP_X
    }
    layerLabels.push({ y: yOffset + CELL_H / 2, count: groups.reduce((sum, [, list]) => sum + list.length, 0) })
    yOffset += bandRows * CELL_H + LAYER_GAP_Y
  }

  return { positions, layerCount, layerLabels }
}
