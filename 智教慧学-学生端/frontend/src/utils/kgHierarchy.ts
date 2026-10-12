import type { GraphNode, GraphData } from '@/api/knowledge'

/** 层级解析结果 */
export interface HierarchyResult {
  /** 顶层章节点（不被任何 Chapter 包含的 Chapter） */
  topLevelChapters: GraphNode[]
  /** chapterId → 子节 Chapter 节点列表 */
  chapterChildren: Map<string, GraphNode[]>
  /** chapterId → 归属的知识点节点列表 */
  chapterKnowledgePoints: Map<string, GraphNode[]>
  /** id → node 快速查找 */
  nodeMap: Map<string, GraphNode>
}

/**
 * 从图谱数据中解析章节层级结构。
 *
 * 规则：
 * - Chapter→Chapter 的"包含"边 = 章节父子关系
 * - Chapter→非Chapter 的"包含"边 = 知识点归属
 * - 不出现在任何 Chapter→Chapter 边 target 位置的 Chapter = 顶层章
 */
export function parseHierarchy(data: GraphData): HierarchyResult {
  const { nodes, edges } = data

  // 1. node 快速查找表
  const nodeMap = new Map<string, GraphNode>()
  for (const n of nodes) {
    nodeMap.set(n.id, n)
  }

  // 2. 分析"包含"边
  const chapterContainsTargets = new Set<string>()
  const chapterChildren = new Map<string, GraphNode[]>()
  const chapterKnowledgePoints = new Map<string, GraphNode[]>()

  for (const e of edges) {
    if (e.relationship_name !== '包含') continue

    const sourceNode = nodeMap.get(e.source)
    const targetNode = nodeMap.get(e.target)
    if (!sourceNode || !targetNode) continue

    const sourceIsChapter = sourceNode.type === 'Chapter'
    const targetIsChapter = targetNode.type === 'Chapter'

    if (sourceIsChapter && targetIsChapter) {
      // 章节父子关系
      chapterContainsTargets.add(e.target)
      const children = chapterChildren.get(e.source) || []
      children.push(targetNode)
      chapterChildren.set(e.source, children)
    } else if (sourceIsChapter && !targetIsChapter) {
      // 知识点归属
      const kps = chapterKnowledgePoints.get(e.source) || []
      kps.push(targetNode)
      chapterKnowledgePoints.set(e.source, kps)
    }
  }

  // 3. 找出顶层章（Chapter 节点中不出现在 chapterContainsTargets 中的）
  const topLevelChapters = nodes
    .filter(n => n.type === 'Chapter' && !chapterContainsTargets.has(n.id))
    .sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'))

  return { topLevelChapters, chapterChildren, chapterKnowledgePoints, nodeMap }
}

/**
 * 根据钻取路径过滤出当前层级应展示的 GraphData。
 */
export function getVisibleData(
  data: GraphData,
  drillPath: GraphNode[],
  hierarchy: HierarchyResult
): GraphData {
  const { topLevelChapters, chapterChildren, chapterKnowledgePoints } = hierarchy

  if (drillPath.length === 0) {
    // 顶层：只展示顶层章
    const visibleNodeIds = new Set(topLevelChapters.map(n => n.id))
    const visibleEdges = data.edges.filter(
      e => visibleNodeIds.has(e.source) && visibleNodeIds.has(e.target)
    )
    return {
      nodes: topLevelChapters,
      edges: visibleEdges,
      stats: {
        total_nodes: topLevelChapters.length,
        total_edges: visibleEdges.length,
        node_types: { Chapter: topLevelChapters.length },
      },
    }
  }

  const currentChapter = drillPath[drillPath.length - 1]
  const subSections = chapterChildren.get(currentChapter.id) || []
  const knowledgePoints = chapterKnowledgePoints.get(currentChapter.id) || []

  if (drillPath.length === 1) {
    // 子节层：展示该章的子节
    if (subSections.length > 0) {
      const visibleNodes = [currentChapter, ...subSections]
      const visibleNodeIds = new Set(visibleNodes.map(n => n.id))
      const visibleEdges = data.edges.filter(
        e => visibleNodeIds.has(e.source) && visibleNodeIds.has(e.target)
      )
      return {
        nodes: visibleNodes,
        edges: visibleEdges,
        stats: {
          total_nodes: visibleNodes.length,
          total_edges: visibleEdges.length,
          node_types: { Chapter: visibleNodes.length },
        },
      }
    } else {
      // 无子节，自动跳到知识点层
      const visibleNodes = [currentChapter, ...knowledgePoints]
      const visibleNodeIds = new Set(visibleNodes.map(n => n.id))
      const visibleEdges = data.edges.filter(
        e => visibleNodeIds.has(e.source) && visibleNodeIds.has(e.target)
      )
      const typeCounter: Record<string, number> = {}
      for (const n of visibleNodes) {
        typeCounter[n.type] = (typeCounter[n.type] || 0) + 1
      }
      return {
        nodes: visibleNodes,
        edges: visibleEdges,
        stats: {
          total_nodes: visibleNodes.length,
          total_edges: visibleEdges.length,
          node_types: typeCounter,
        },
      }
    }
  }

  // drillPath.length === 2: 知识点层
  const visibleNodes = [currentChapter, ...knowledgePoints]
  const visibleNodeIds = new Set(visibleNodes.map(n => n.id))
  const visibleEdges = data.edges.filter(
    e => visibleNodeIds.has(e.source) && visibleNodeIds.has(e.target)
  )
  const typeCounter: Record<string, number> = {}
  for (const n of visibleNodes) {
    typeCounter[n.type] = (typeCounter[n.type] || 0) + 1
  }
  return {
    nodes: visibleNodes,
    edges: visibleEdges,
    stats: {
      total_nodes: visibleNodes.length,
      total_edges: visibleEdges.length,
      node_types: typeCounter,
    },
  }
}

/**
 * 判断节点是否应该触发钻取（Chapter 节点→钻取；非 Chapter→null 表示显示详情面板）
 */
export function tryDrillInto(
  node: GraphNode,
  drillPath: GraphNode[],
  hierarchy: HierarchyResult
): GraphNode[] | null {
  if (node.type === 'Chapter') {
    // 防止重复钻取同一个节点
    if (drillPath.length > 0 && drillPath[drillPath.length - 1].id === node.id) {
      return null
    }
    return [...drillPath, node]
  }
  return null // 非 Chapter → 外部处理为详情面板
}

/**
 * 章节子树（含子章递归）的全部知识点 id（防环）。
 *
 * 合并链路的"语义挂载"（笔记章挂到基准图已有章下）与笔记内 LLM 抽取的
 * "笔记章包含已有章"可能同时存在，章树出现环（2026-10-12 实测：
 * 儿子-兄弟表示法实例 ↔ 儿子-兄弟表示法 互包）——分类题库/做题记录的
 * 章归组递归在环上失控会卡死渲染。同一章在本次收集内只展开一次。
 */
export function collectChapterKpIds(h: HierarchyResult, chapterId: string): Set<string> {
  const ids = new Set<string>()
  const visited = new Set<string>()
  const walk = (id: string) => {
    if (visited.has(id)) return
    visited.add(id)
    for (const kp of h.chapterKnowledgePoints.get(id) || []) ids.add(kp.id)
    for (const c of h.chapterChildren.get(id) || []) walk(c.id)
  }
  walk(chapterId)
  return ids
}

/**
 * 全图聚簇确定性布局（图谱可视化第二批）。
 *
 * 按"包含"树把整图分成若干簇（唯一根章时其子章各成一簇，否则顶层章自成一簇），
 * 簇在画布上按网格摆布，簇内节点绕簇心按黄角度螺旋排布（度数降序，枢纽靠中心）。
 * 并集归属的知识点只进第一个遇到的簇（确定性：按数据顺序）。
 * 返回 nodeId → 画布坐标；配合 ECharts graph layout:'none' 渲染，覆盖力导向
 * "全图一坨毛线"的问题——空间分区让课程结构一眼可读。
 */
export function computeClusterLayout(data: GraphData): Map<string, { x: number; y: number }> {
  const nodeMap = new Map(data.nodes.map(n => [n.id, n]))
  const contains = new Map<string, string[]>() // 章 → 直接包含的节点（子章 + 知识点）
  const containedChapters = new Set<string>()

  for (const e of data.edges) {
    if (e.relationship_name !== '包含') continue
    const source = nodeMap.get(e.source)
    const target = nodeMap.get(e.target)
    if (!source || !target || source.type !== 'Chapter' || source.id === target.id) continue
    const arr = contains.get(e.source) || []
    arr.push(target.id)
    contains.set(e.source, arr)
    if (target.type === 'Chapter') containedChapters.add(target.id)
  }

  const topLevel = data.nodes
    .filter(n => n.type === 'Chapter' && !containedChapters.has(n.id))
    .sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'))

  let rootNode: GraphNode | null = null
  let anchors: GraphNode[]
  if (topLevel.length === 1) {
    // 唯一根章（如"数据结构"）：其子章各成一簇，根章悬浮在画布顶部中央
    rootNode = topLevel[0]
    anchors = (contains.get(rootNode.id) || [])
      .map(id => nodeMap.get(id))
      .filter((n): n is GraphNode => Boolean(n && n.type === 'Chapter'))
      .sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'))
  } else {
    anchors = topLevel
  }

  const positions = new Map<string, { x: number; y: number }>()
  const assigned = new Set<string>(rootNode ? [rootNode.id] : [])
  const clusters: GraphNode[][] = []
  for (const anchor of anchors) {
    const bucket: GraphNode[] = [anchor]
    assigned.add(anchor.id)
    const stack = [anchor.id]
    const visited = new Set<string>([anchor.id])
    while (stack.length) {
      const chapterId = stack.pop() as string
      for (const childId of contains.get(chapterId) || []) {
        if (visited.has(childId)) continue
        visited.add(childId)
        const node = nodeMap.get(childId)
        if (!node || assigned.has(childId)) continue
        assigned.add(childId)
        bucket.push(node)
        if (node.type === 'Chapter') stack.push(childId)
      }
    }
    clusters.push(bucket)
  }
  // 挂不进任何章节子树的节点 → 兜底簇（与题库"未挂接"兜底卡同语义）
  const orphans = data.nodes.filter(n => !assigned.has(n.id))
  if (orphans.length > 0) clusters.push(orphans)

  // 网格摆簇 + 簇内黄角度螺旋（SPACING ≥ 最大球径 70 + 间隙，保证球不相叠）
  const SPACING = 94
  const CELL_PAD = 90
  const sized = clusters.map(bucket => ({
    bucket,
    radius: SPACING * Math.sqrt(Math.max(1, bucket.length)),
  }))
  const cols = Math.max(1, Math.ceil(Math.sqrt(sized.length)))
  const cellWidths = sized.map(s => s.radius * 2 + CELL_PAD)
  const rowHeights: number[] = []
  for (let i = 0; i < sized.length; i += cols) {
    rowHeights.push(Math.max(...sized.slice(i, i + cols).map(s => s.radius * 2 + CELL_PAD)))
  }

  let yOffset = rootNode ? 240 : 0 // 顶部留根章位置
  let idx = 0
  for (let row = 0; idx < sized.length; row += 1) {
    const rowHeight = rowHeights[row]
    let xOffset = 0
    for (let col = 0; col < cols && idx < sized.length; col += 1, idx += 1) {
      const { bucket } = sized[idx]
      const cx = xOffset + cellWidths[idx] / 2
      const cy = yOffset + rowHeight / 2
      const ordered = [...bucket].sort((a, b) => (b.degree || 0) - (a.degree || 0))
      ordered.forEach((node, i) => {
        const angle = i * 2.399963 // 黄金角 ~137.5°，均匀铺开不重叠
        const r = i === 0 ? 0 : SPACING * Math.sqrt(i)
        positions.set(node.id, {
          x: cx + r * Math.cos(angle),
          y: cy + r * Math.sin(angle),
        })
      })
      xOffset += cellWidths[idx] + 120
    }
    yOffset += rowHeight + 140
  }

  if (rootNode) {
    const xs = [...positions.values()].map(p => p.x)
    positions.set(rootNode.id, { x: (Math.min(...xs) + Math.max(...xs)) / 2, y: 0 })
  }
  return positions
}

