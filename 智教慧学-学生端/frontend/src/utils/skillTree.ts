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

// ── M2 专属拓扑布局（docs/plans/智教慧学-技能树-依赖解锁闯关地图.md 拍板：依赖分层为底；
// 2026-10-12 拍板修订：分层改为教材章序锚定，见 STATUS）────

export interface SkillTreeLayout {
  /** nodeId → 画布坐标（y 随层号向下增大），配合 ECharts graph layout:'none' 渲染 */
  positions: Map<string, { x: number; y: number }>
  /** 层数（=章数） */
  layerCount: number
  /** 每层标签：章名、节点数、行带首行中心的 y（KG2D 据此画章标签伪节点） */
  layerLabels: Array<{ y: number; count: number; title: string }>
}

// 格子 ≥ 最大球径 70 + 球下名字两行；同章一行带内网格排布，层间留依赖边走线空间
const CELL_W = 116
const CELL_H = 132
const MAX_COLS = 8
const LAYER_GAP_Y = 64
/** 层标签伪节点相对行带左缘的 x 偏移（KG2D 消费） */
export const SKILL_LAYER_LABEL_OFFSET_X = 40

/**
 * 章序：提取「第N章」编号作为教材教学序；无编号章（笔记/结语等合并章）排在
 * 编号章之后（同层内再按名字序稳定排列）。
 */
export function chapterOrderOf(name: string): number {
  const m = name.match(/第(\d+)章/)
  return m ? parseInt(m[1] as string, 10) : Number.MAX_SAFE_INTEGER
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
 * 技能树专属布局：按**挂接章的教材序**分层（第1章在上、第8章在下，合并笔记章靠后），
 * 层内按名字 zh-CN 音序网格排布。章/节节点不参与布局。
 *
 * 2026-10-12 拍板修订（原"依赖最长链分层"）：真实图数据体检发现依赖边存在概念粒度
 * 不一致的链式噪声（细术语逐词互挂，最长链 14+ 层，逐段都"合理"串联却荒谬），撑不起
 * 精确的拓扑分层——改为章序锚定后视图稳定且与教材对齐。**依赖边保留**：四态解锁判定
 * （computeSkillStates）与视图连线不受影响，只是不再决定层深。
 */
export function computeSkillTreeLayout(data: GraphData): SkillTreeLayout {
  const nodes = data.nodes.filter(n => n.type !== 'Chapter')
  const UNGROUPED = '未挂接知识点'
  const byChapter = new Map<string, GraphNode[]>()
  for (const n of nodes) {
    pushUniqueList(byChapter, n.chapterName || UNGROUPED, n)
  }
  const chapters = [...byChapter.keys()].sort((a, b) =>
    chapterOrderOf(a) - chapterOrderOf(b) || a.localeCompare(b, 'zh-CN'))

  const positions = new Map<string, { x: number; y: number }>()
  const layerLabels: Array<{ y: number; count: number; title: string }> = []
  let yOffset = 0
  for (const chapter of chapters) {
    const members = (byChapter.get(chapter) || [])
      .slice()
      .sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'))
    members.forEach((n, i) => {
      positions.set(n.id, {
        x: (i % MAX_COLS) * CELL_W + CELL_W / 2,
        y: yOffset + Math.floor(i / MAX_COLS) * CELL_H + CELL_H / 2,
      })
    })
    const rows = Math.max(1, Math.ceil(members.length / MAX_COLS))
    layerLabels.push({
      y: yOffset + CELL_H / 2,
      count: members.length,
      title: `${chapter} · ${members.length} 点`,
    })
    yOffset += rows * CELL_H + LAYER_GAP_Y
  }

  return { positions, layerCount: chapters.length, layerLabels }
}
