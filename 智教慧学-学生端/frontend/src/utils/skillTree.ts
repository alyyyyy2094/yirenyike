/**
 * 技能树闯关地图状态机（纯函数零副作用）—— docs/plans/一人一课-技能树-依赖解锁闯关地图.md
 *
 * 口径（立项拍板 2026-10-11，2026-12-01 补置信门禁）：
 * - 解锁线与掌握度染色绿档同线（≥0.7），不发明第二套阈值；
 * - 解锁还要求置信至少 medium（后端已按作答次数封顶：1 次≤0.5、2 次≤0.8、
 *   3 次≤0.9、4 次起才可满 5 分）——一次答对不再直接显示"已掌握"；
 * - "依赖/前提"边方向：source=前置 → target=依赖方（与写入端 prompt、前置链路点亮同口径）；
 * - 锁定只作用于未学节点（mastery==null）——进行中/已掌握不被锁（已在学不堵死）；
 * - 环防御宁松勿紧：前置环上的节点一律不锁（假锁定会堵死学习路径，环内可先练）；
 * - 自环边防御性跳过（图数据读接口不过滤自环，极旧数据可能出现）；
 * - 章/节聚合节点不参与四态（章掌握度是聚合值，当门槛会"一章没学完全锁死"）。
 */
import type { GraphData, GraphEdge, GraphNode } from '@/api/knowledge'

export const UNLOCK_BAR = 0.7
export const UNLOCK_CONFIDENCE = new Set(['medium', 'high'])
export const PREREQ_RELATIONS = new Set(['依赖', '前提'])

function confidenceReady(node: GraphNode | undefined): boolean {
  return !!node && !!node.mastery_confidence && UNLOCK_CONFIDENCE.has(node.mastery_confidence)
}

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
 *
 * 2026-10-12 拍板修订：**锁定只由跨章前置决定**——前置与节点主章相同（同章）时
 * 不参与锁定，章内先后由教材顺序保证，避免细术语边（子结点→父结点级）造成碎锁；
 * 任一端无章归属（未挂接）按跨章处理（保守保留锁定）。环防御不变。
 */
export function computeSkillStates(nodes: GraphNode[], edges: GraphEdge[]): Map<string, SkillState> {
  const nodeById = new Map(nodes.map((n) => [n.id, n]))
  const mainChapters = computeMainChapters(nodes, edges)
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
    if (m != null && m >= UNLOCK_BAR && confidenceReady(node)) {
      state = 'mastered'
    } else if (m != null) {
      state = 'learning'
    } else {
      const myChapter = mainChapters.get(node.id)
      for (const pid of prereqIds.get(node.id) || []) {
        // 同章前置不参与锁定（章内先后由教材顺序保证）
        if (myChapter && mainChapters.get(pid) === myChapter) continue
        const p = nodeById.get(pid)
        if (!p || p.mastery == null || p.mastery < UNLOCK_BAR || !confidenceReady(p)) {
          missing.push(p?.name || pid)
        }
      }
      if (missing.length && !cyclic.has(node.id)) state = 'locked'
      else state = 'unlocked'
    }
    states.set(node.id, { state, missing })
  }
  return states
}

/**
 * 知识点主章归属（根章的直接子章，即"第N章"级）：优先读节点已注入的 chapterName
 * （KnowledgeExplore 组装视图数据时注入），否则从"包含"边解析——直接挂接章沿父子链
 * 上溯、多父（并集归属）取教材序最小者——归入最早可学的章，确定性稳定。
 * KnowledgeExplore 的章色标注与 computeSkillStates 的同章判定共用此口径。
 */
export function computeMainChapters(nodes: GraphNode[], edges: GraphEdge[]): Map<string, string> {
  const nodeById = new Map(nodes.map(n => [n.id, n]))
  const parentOf = new Map<string, string>()
  const directChapter = new Map<string, Set<string>>() // 知识点 → 直接挂接章 id 集（并集语义）
  for (const e of edges) {
    if ((e.relationship_name || '').trim() !== '包含') continue
    const s = nodeById.get(e.source)
    const t = nodeById.get(e.target)
    if (!s || !t || s.type !== 'Chapter' || s.id === t.id) continue
    if (t.type === 'Chapter') {
      if (!parentOf.has(t.id)) parentOf.set(t.id, s.id)
    } else {
      const set = directChapter.get(t.id) || new Set<string>()
      set.add(s.id)
      directChapter.set(t.id, set)
    }
  }
  const isChapter = new Set(nodes.filter(n => n.type === 'Chapter').map(n => n.id))
  const rootCache = new Map<string, string>()
  const climb = (cid: string): string => {
    if (rootCache.has(cid)) return rootCache.get(cid)!
    const chain: string[] = []
    const seen = new Set<string>([cid])
    let cur = cid
    while (!rootCache.has(cur)) {
      chain.push(cur)
      const parent = parentOf.get(cur)
      // 停在顶层章的直接子章（parent 是顶层 / 无 parent），或防环兜底
      if (!parent || parent === cur || seen.has(parent) || !parentOf.get(parent)) break
      seen.add(parent)
      cur = parent
    }
    const root = rootCache.get(cur) || nodeById.get(cur)?.name || '未挂接'
    for (const id of chain) rootCache.set(id, root)
    return root
  }
  const result = new Map<string, string>()
  for (const n of nodes) {
    if (n.type === 'Chapter') continue
    if (n.chapterName) {
      result.set(n.id, n.chapterName)  // 已注入的字段优先（视图数据组装方注入）
      continue
    }
    const chapters = [...(directChapter.get(n.id) || [])].filter(c => isChapter.has(c))
    if (!chapters.length) {
      result.set(n.id, '未挂接')
      continue
    }
    const mains = new Set(chapters.map(climb))
    // 多父归属（并集语义）取教材序最小者——归入最早可学的章，确定性稳定
    result.set(n.id, [...mains].sort(
      (a, b) => chapterOrderOf(a) - chapterOrderOf(b) || a.localeCompare(b, 'zh-CN'),
    )[0])
  }
  return result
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

// ── M2 专属拓扑布局（docs/plans/一人一课-技能树-依赖解锁闯关地图.md 拍板：依赖分层为底；
// 2026-10-12 拍板修订：分层改为教材章序锚定，见 STATUS）────

export interface SkillTreeLayout {
  /** nodeId → 画布坐标（y 随层号向下增大），配合 ECharts graph layout:'none' 渲染 */
  positions: Map<string, { x: number; y: number }>
  /** 层数（=章数） */
  layerCount: number
  /** 每层标签：章名、节点数、已掌握数、行带首行中心的 y（KG2D 据此画章标签伪节点与行带进度条） */
  layerLabels: Array<{ y: number; count: number; mastered: number; title: string }>
}

// 格子 ≥ 最大球径 70 + 球下名字两行；同章一行带内网格排布，层间留依赖边走线空间。
// 2026-10-13 用户反馈"太密"：ECharts 会把整图 fit 进视口（等比缩放），故单行李放更多列
// （减少总行数）比单纯放大格子更能拉开屏幕上的实际间距——MAX_COLS 8→12，格子与层间距同步放大。
const CELL_W = 132
const CELL_H = 152
const MAX_COLS = 12
const LAYER_GAP_Y = 88
/** 层标签伪节点相对行带左缘的 x 偏移（KG2D 消费） */
export const SKILL_LAYER_LABEL_OFFSET_X = 40

/**
 * 章序：提取「第N章」编号作为教材教学序；数字开头的子章名（"1.1 数据结构的基本概念"→1、
 * "5.6 哈夫曼树与哈夫曼编码"→5）取首段编号——可学清单按直接挂接章分组时组名是子章级，
 * 不认子章名会把全部子章组打到无编号章的垫底区（实测"第2章"组跳到"1.1"前）；
 * 无编号章（笔记/结语等合并章）排在编号章之后（同层内再按名字序稳定排列）。
 */
export function chapterOrderOf(name: string): number {
  const m = name.match(/第(\d+)章/)
  if (m) return parseInt(m[1] as string, 10)
  const sub = name.match(/^\s*(\d+)(?:\.\d+)?/)
  return sub ? parseInt(sub[1] as string, 10) : Number.MAX_SAFE_INTEGER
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
 * 章内小节组的排序键（层内分组排序，2026-10-13 用户反馈"看着乱"的治理之一）：
 * '' = 章头直挂组（主章本身直接挂接，如"树的定义"级章头概念）排最前；
 * "N.x" 编号小节按编号升序；无编号小节（笔记合并产生的节名）随编号组之后按名字序。
 * 同组内仍按名字 zh-CN 音序——相关概念（同小节）聚拢成段，替代纯音序把
 * "二叉树/二叉排序树/线索二叉树"打散到行首行尾的无结构排布。
 */
function sectionRank(section: string | undefined): [number, number, number, string] {
  if (!section) return [0, 0, 0, '']
  const m = section.match(/^(\d+)(?:\.(\d+))?/)
  if (m) return [1, parseInt(m[1] as string, 10), m[2] ? parseInt(m[2], 10) : -1, section]
  return [1, Number.MAX_SAFE_INTEGER, 0, section]
}

export function compareSectionRank(a: string | undefined, b: string | undefined): number {
  const ra = sectionRank(a)
  const rb = sectionRank(b)
  for (let i = 0; i < ra.length; i += 1) {
    if (ra[i] !== rb[i]) return (ra[i] as number) - (rb[i] as number)
  }
  return 0
}

/**
 * 技能树专属布局：按**挂接章的教材序**分层（第1章在上、第8章在下，合并笔记章靠后），
 * 层内按小节组排序（skillSection 注入，''=章头直挂组最前；无注入时退化为纯名字音序），
 * 组内名字 zh-CN 音序。章/节节点不参与布局。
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
  const layerLabels: Array<{ y: number; count: number; mastered: number; title: string }> = []
  let yOffset = 0
  for (const chapter of chapters) {
    const members = (byChapter.get(chapter) || [])
      .slice()
      .sort((a, b) =>
        compareSectionRank(a.skillSection, b.skillSection)
        || a.name.localeCompare(b.name, 'zh-CN'))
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
      mastered: members.filter(n => (n.mastery ?? 0) >= UNLOCK_BAR).length,
      title: `${chapter} · ${members.length} 点`,
    })
    yOffset += rows * CELL_H + LAYER_GAP_Y
  }

  return { positions, layerCount: chapters.length, layerLabels }
}

/**
 * 每个 Chapter 节点 → 所属"根章直接子章"的名字与深度（根章自身 → 自身名字、深度 0）。
 * 供 KnowledgeExplore 做技能树小节组注入：知识点的直接挂接章里，根与主章一致、
 * 深度最大（最具体）的那个小节即其层内分组。与 computeMainChapters 的上溯口径一致。
 */
export function computeChapterRootNames(
  nodes: GraphNode[],
  edges: GraphEdge[],
): Map<string, { root: string; depth: number }> {
  const nodeById = new Map(nodes.map(n => [n.id, n]))
  const parentOf = new Map<string, string>()
  for (const e of edges) {
    if ((e.relationship_name || '').trim() !== '包含') continue
    const s = nodeById.get(e.source)
    const t = nodeById.get(e.target)
    if (!s || !t || s.type !== 'Chapter' || t.type !== 'Chapter' || s.id === t.id) continue
    if (!parentOf.has(t.id)) parentOf.set(t.id, s.id)
  }
  const cache = new Map<string, { root: string; depth: number }>()
  const resolve = (cid: string): { root: string; depth: number } => {
    const hit = cache.get(cid)
    if (hit) return hit
    const chain: string[] = []
    const seen = new Set<string>([cid])
    let cur = cid
    while (!cache.has(cur)) {
      chain.push(cur)
      const parent = parentOf.get(cur)
      // 停在顶层章的直接子章（parent 是顶层 / 无 parent，与 computeMainChapters 同口径），或防环兜底
      if (!parent || parent === cur || seen.has(parent) || !parentOf.get(parent)) break
      seen.add(parent)
      cur = parent
    }
    // 命中缓存提前停：chain 里存的是爬过的每一步（cached cur 未入 chain），步数=chain.length；
    // 正常断点停（cur 即根章直接子章）：步数=chain.length-1
    const cached = cache.get(cur)
    const steps = cached ? chain.length : Math.max(0, chain.length - 1)
    const result = {
      root: cached ? cached.root : (nodeById.get(cur)?.name || '未挂接'),
      depth: (cached?.depth ?? 0) + steps,
    }
    for (const id of chain) cache.set(id, result)
    return result
  }
  const result = new Map<string, { root: string; depth: number }>()
  for (const n of nodes) {
    if (n.type !== 'Chapter') continue
    result.set(n.id, resolve(n.id))
  }
  return result
}

// ── 学习路径生成（docs/plans/一人一课-学习路径-依赖补齐路径生成.md，2026-10-12 立项）────

/** 补齐路径单站：环上的互为前置节点归并为同一站 */
export interface PrereqPathStop {
  node: GraphNode
  /** 与该站互为前置的环成员（含 node 自身；非环站为 undefined） */
  cycleMembers?: GraphNode[]
}

export interface PrereqPath {
  stops: PrereqPathStop[]
  /** 闭包超上限被截断的站数 */
  truncated: number
  /** 闭包内尚未掌握的知识点总数（截断前，环成员分别计数） */
  totalInClosure: number
  /** 闭包内全部知识点数，供当前目标进度展示 */
  total: number
  nodeIds: string[]
}

export const PREREQ_PATH_CAP = 40

/**
 * 从目标知识点沿"依赖/前提"边收集传递前置闭包，生成补齐路径（学习路径立项 M1）：
 * - 闭包而非最短路径（学到一半发现还缺前置是路径产品的经典穿帮）；
 * - 剔除已掌握（≥UNLOCK_BAR，与染色绿档/解锁线同线）；进行中（0.3~0.7）保留；
 * - 强连通分量归并同站后拓扑排序；可同时学习的站按主章教材序、名字排序；
 * - 目标节点本身是路径的一员（末站语义）；超 PREREQ_PATH_CAP 截断并如实上报。
 * 纯前端零接口：图数据与掌握度 KnowledgeExplore 已全量持有。
 */
export function computePrereqPath(
  targetId: string,
  nodes: GraphNode[],
  edges: GraphEdge[],
): PrereqPath {
  const nodeById = new Map(nodes.map((n) => [n.id, n]))
  const target = nodeById.get(targetId)
  if (!target || target.type === 'Chapter') {
    return { stops: [], truncated: 0, totalInClosure: 0, total: 0, nodeIds: [] }
  }
  // 前置邻接表（target ← source），跳过自环与章节节点
  const prereqIds = new Map<string, string[]>()
  for (const e of edges) {
    const rel = (e.relationship_name || '').trim()
    if (!PREREQ_RELATIONS.has(rel)) continue
    if (e.source === e.target) continue
    const src = nodeById.get(e.source)
    const dst = nodeById.get(e.target)
    if (!src || !dst || src.type === 'Chapter' || dst.type === 'Chapter') continue
    const list = prereqIds.get(e.target) || []
    list.push(e.source)
    prereqIds.set(e.target, list)
  }
  // 传递闭包（BFS，含目标）
  const closure = new Set<string>([targetId])
  const queue = [targetId]
  while (queue.length) {
    const cur = queue.shift() as string
    for (const p of prereqIds.get(cur) || []) {
      if (!closure.has(p)) {
        closure.add(p)
        queue.push(p)
      }
    }
  }
  const mainChapters = computeMainChapters(nodes, edges)
  const compare = (a: GraphNode, b: GraphNode) => {
    const ca = mainChapters.get(a.id) || ''
    const cb = mainChapters.get(b.id) || ''
    return chapterOrderOf(ca) - chapterOrderOf(cb)
      || ca.localeCompare(cb, 'zh-CN')
      || a.name.localeCompare(b.name, 'zh-CN') || a.id.localeCompare(b.id)
  }
  // Tarjan：两个环之间有单向依赖时仍须保留先后，不能按无向连通分量混并。
  const indices = new Map<string, number>()
  const low = new Map<string, number>()
  const stack: string[] = []
  const onStack = new Set<string>()
  const components: GraphNode[][] = []
  const compOf = new Map<string, number>()
  function visit(id: string) {
    indices.set(id, indices.size)
    low.set(id, indices.get(id)!)
    stack.push(id)
    onStack.add(id)
    for (const p of prereqIds.get(id) || []) {
      if (!indices.has(p)) {
        visit(p)
        low.set(id, Math.min(low.get(id)!, low.get(p)!))
      } else if (onStack.has(p)) low.set(id, Math.min(low.get(id)!, indices.get(p)!))
    }
    if (low.get(id) !== indices.get(id)) return
    const members: GraphNode[] = []
    let member: string
    do {
      member = stack.pop()!
      onStack.delete(member)
      compOf.set(member, components.length)
      members.push(nodeById.get(member)!)
    } while (member !== id)
    components.push(members.sort(compare))
  }
  for (const id of closure) if (!indices.has(id)) visit(id)
  const dependencies = components.map(() => new Set<number>())
  for (const id of closure) for (const p of prereqIds.get(id) || []) {
    const dst = compOf.get(id)!, src = compOf.get(p)!
    if (dst !== src) dependencies[dst].add(src)
  }
  // 在完整闭包上排序后再过滤已掌握点，防止跨过已掌握中间点丢失更早的前置。
  const stops: PrereqPathStop[] = []
  const remaining = new Set(components.map((_, i) => i))
  let pending = 0
  while (remaining.size) {
    const ready = [...remaining].filter(i => dependencies[i].size === 0)
      .sort((a, b) => compare(components[a][0], components[b][0]))
    const c = ready[0]
    remaining.delete(c)
    for (const deps of dependencies) deps.delete(c)
    const members = components[c].filter(n => !Number.isFinite(n.mastery) || (n.mastery ?? 0) < UNLOCK_BAR)
    pending += members.length
    if (members.length) stops.push({ node: members[0], ...(components[c].length > 1 ? { cycleMembers: members } : {}) })
  }
  const truncated = Math.max(0, stops.length - PREREQ_PATH_CAP)
  return { stops: stops.slice(0, PREREQ_PATH_CAP), truncated, totalInClosure: pending, total: closure.size, nodeIds: [...closure] }
}
