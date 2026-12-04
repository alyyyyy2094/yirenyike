/** 图谱 2D 的纯布局/标签/配色规则；DOM 叠加层在 useGraphOverlay 中维护。 */
import type { GraphEdge, GraphNode } from '@/api/knowledge'
import { TYPE_COLORS } from '@/constants/knowledgeColors'
import { SKILL_LAYER_LABEL_OFFSET_X, type SkillTreeLayout } from '@/utils/skillTree'

export interface ChartNodePayload {
  id: string
  name: string
  value: number
  symbolSize: number
  itemStyle: Record<string, unknown>
  label: Record<string, unknown>
  labelLayout: Record<string, unknown>
  symbol?: string
  /** 确定性布局坐标（layout:'none' 时随节点下发；力导向模式缺省） */
  x?: number
  y?: number
  /** 层标签等伪节点不携带（click/dblclick 处理器据此不向外发事件） */
  rawNode?: GraphNode
}

export interface EdgeVisualStyle {
  baseWidth: number
  baseOpacity: number
  color: string
  dashed: string
  isStructural: boolean
  isDependency: boolean
}

export interface NameCandidate {
  id: string
  x: number
  y: number
  width: number
  priority: number
}

export interface SkillView {
  zoom: number
  center: [number, number]
}

export const DEPENDENCY_RELATIONS = new Set(['依赖', '前提'])

export const RELATION_COLORS: Record<string, string> = {
  使用: '#A78BFA',
  属于: '#F59E0B',
  应用: '#34D399',
  基于: '#F97316',
  实现: '#F472B6',
  组成部分: '#94A3B8',
}

export function getRelationColor(edge: { relationship_name: string }): string {
  const relationName = edge.relationship_name.trim()
  if (DEPENDENCY_RELATIONS.has(relationName)) return '#38BDF8'
  return RELATION_COLORS[relationName] || '#94A3B8'
}

// 掌握度档位色（方向一"图谱按我染色"）：灰=未学 / 红=薄弱 / 黄=进行中 / 绿=已掌握
export const MASTERY_BAND = {
  none: '#94A3B8',
  weak: '#EF4444',
  mid: '#F59E0B',
  good: '#10B981',
} as const

export function masteryBandColor(mastery: number | null | undefined): string {
  if (mastery == null) return MASTERY_BAND.none
  if (mastery < 0.3) return MASTERY_BAND.weak
  if (mastery < 0.7) return MASTERY_BAND.mid
  return MASTERY_BAND.good
}

/** 叠加层缓存签名：掌握度/度数/锁定/章色/三类状态计数任一变化即重建（含角标）。 */
export function waveSignature(node: GraphNode): string {
  return [
    node.mastery ?? 'na',
    node.degree ?? 0,
    node.locked ? 1 : 0,
    node.chapterColor ?? '',
    node.stuck_open ?? 0,
    node.mistake_active ?? 0,
    node.review_due ?? 0,
  ].join(':')
}

/**
 * 前置链路回溯：从焦点节点沿"依赖/前提"边向上游走。
 * 深度 6 层、上限 12 节点，防枢纽节点点亮半个图。
 */
export function computeDependencyChain(
  nodes: GraphNode[],
  edges: GraphEdge[],
  focusNodeId: string | null | undefined,
): { nodeIds: Set<string>; edgeKeys: Set<string> } {
  const nodeIds = new Set<string>()
  const edgeKeys = new Set<string>()
  if (!focusNodeId) return { nodeIds, edgeKeys }
  const visible = new Set(nodes.map(node => node.id))
  const incoming = new Map<string, Array<{ source: string; rel: string }>>()
  for (const edge of edges) {
    const rel = edge.relationship_name.trim()
    if (!DEPENDENCY_RELATIONS.has(rel)) continue
    if (!visible.has(edge.source) || !visible.has(edge.target)) continue
    const list = incoming.get(edge.target) || []
    list.push({ source: edge.source, rel })
    incoming.set(edge.target, list)
  }
  const visited = new Set<string>([focusNodeId])
  let frontier: string[] = [focusNodeId]
  let depth = 0
  while (frontier.length && depth < 6 && nodeIds.size < 12) {
    const next: string[] = []
    for (const nodeId of frontier) {
      for (const { source, rel } of incoming.get(nodeId) || []) {
        if (visited.has(source)) continue
        visited.add(source)
        nodeIds.add(source)
        edgeKeys.add(`${source}->${nodeId}:${rel}`)
        next.push(source)
        if (nodeIds.size >= 12) break
      }
      if (nodeIds.size >= 12) break
    }
    frontier = next
    depth += 1
  }
  return { nodeIds, edgeKeys }
}

/**
 * 大图只给三类节点常显名字：枢纽（度数前 10%）、薄弱（有记录且 <0.3）、焦点；
 * 小图（≤30 节点）全显。
 */
export function computeLabelTier(
  nodes: GraphNode[],
  focusNodeId: string | null | undefined,
  extraIds?: Set<string>,
): Set<string> {
  const tier = new Set<string>()
  if (focusNodeId) tier.add(focusNodeId)
  if (extraIds) for (const id of extraIds) tier.add(id)
  if (nodes.length <= 30) {
    for (const node of nodes) tier.add(node.id)
    return tier
  }
  const sorted = [...nodes].sort((a, b) => (b.degree || 0) - (a.degree || 0))
  const hubCount = Math.max(8, Math.round(nodes.length * 0.1))
  for (const node of sorted.slice(0, hubCount)) tier.add(node.id)
  for (const node of nodes) {
    if (node.mastery != null && node.mastery < 0.3) tier.add(node.id)
  }
  return tier
}

export function buildChartNode(
  node: GraphNode,
  tier: Set<string>,
  options: { showLabels: boolean; showMasteryWave: boolean; textColor: string },
): ChartNodePayload {
  const mastery = Math.max(0, Math.min(1, node.mastery || 0))
  const symbolSize = Math.max(30, Math.min(70, 20 + (node.degree || 0) * 3))
  const percentText = `${Math.round(mastery * 100)}%`
  const nameGap = 4
  const nameLineHeight = 15
  const percentLineHeight = Math.round(symbolSize)
  // 标签分级：名字仅对分级节点（或"标签"开关全开）显示，百分比恒显示
  const showName = options.showLabels || tier.has(node.id)
  // 技能树模式：前置未掌握的未学节点 🔒 前缀（锁定语义见 utils/skillTree.ts）
  const displayName = node.locked ? `🔒 ${node.name}` : node.name

  // 水球模式对章/知识点统一生效，水色按掌握档位（区别于节点类型色）；
  // 未学过（mastery=null）呈灰色空球——档位说明见 KnowledgeExplore 图例
  const waveMode = options.showMasteryWave
  const nodeColor = node.type === 'Chapter' ? '#6366F1' : (TYPE_COLORS[node.type] || '#94A3B8')
  return {
    id: node.id,
    name: node.name,
    value: node.degree || 1,
    symbolSize,
    itemStyle: {
      color: waveMode ? 'rgba(15, 23, 42, 0.01)' : nodeColor,
      borderColor: waveMode ? 'transparent' : '#fff',
      borderWidth: waveMode ? 0 : 2,
      opacity: waveMode ? 0.01 : (node.locked ? 0.35 : 1),
      shadowBlur: waveMode ? 0 : 10,
      shadowColor: 'rgba(99, 102, 241, 0.5)',
    },
    label: {
      show: !waveMode,
      position: 'inside',
      offset: showName ? [0, Math.round((nameGap + nameLineHeight) / 2)] : [0, 0],
      formatter: node.type === 'Chapter'
        ? `{name|${node.name}}`
        : showName
          ? `{pct|${percentText}}\n{name|${displayName}}`
          : `{pct|${percentText}}`,
      rich: {
        pct: {
          // 水球模式字浮在画布上跟主题走；普通模式字在类型色填充内部，白字恒可读
          color: waveMode ? options.textColor : '#fff',
          fontSize: Math.max(14, Math.min(24, Math.round(symbolSize * 0.34))),
          fontWeight: 700,
          align: 'center',
          lineHeight: percentLineHeight,
          textShadowBlur: 8,
          textShadowColor: 'rgba(15, 23, 42, 0.35)',
        },
        name: {
          color: waveMode ? options.textColor : '#334155',
          fontSize: 12,
          fontWeight: 700,
          align: 'center',
          width: Math.max(88, Math.round(symbolSize * 2.4)),
          overflow: 'break',
          lineHeight: nameLineHeight,
          padding: [nameGap, 0, 0, 0],
          textShadowBlur: 2,
          textShadowColor: 'rgba(255, 255, 255, 0.92)',
        },
      },
    },
    labelLayout: {
      hideOverlap: true,
    },
    ...(waveMode ? { symbol: 'circle' } : {}),
    rawNode: node,
  }
}

/** 技能树层标签伪节点：行带左侧"章名 · N 点"（无 rawNode，点击不外发事件）。 */
export function buildSkillLayerNodes(
  skillLayout: SkillTreeLayout,
  textColor: string,
): ChartNodePayload[] {
  if (!skillLayout.layerCount) return []
  const xs = [...skillLayout.positions.values()].map(point => point.x)
  const minX = xs.length ? Math.min(...xs) : 0
  return skillLayout.layerLabels.map((label, index) => ({
    id: `__skill_layer_${index}`,
    name: label.title,
    value: 0,
    symbolSize: 0,
    itemStyle: { color: 'transparent' },
    label: {
      show: true,
      position: 'left',
      formatter: `{lyr|${label.title}}`,
      rich: {
        lyr: {
          color: textColor,
          fontSize: 12,
          fontWeight: 700,
          opacity: 0.75,
          align: 'right',
        },
      },
    },
    labelLayout: { hideOverlap: false },
    x: minX - SKILL_LAYER_LABEL_OFFSET_X,
    y: label.y,
  }))
}

/** 技能树初始视图：放大到可读比例并从左上角开始，而非全图 fit。 */
export function computeSkillView(
  positions: Map<string, { x: number; y: number }>,
  width: number,
  height: number,
): SkillView | null {
  const points = [...positions.values()]
  if (!points.length) return null
  const minX = Math.min(...points.map(point => point.x))
  const maxX = Math.max(...points.map(point => point.x))
  const minY = Math.min(...points.map(point => point.y))
  const maxY = Math.max(...points.map(point => point.y))
  const viewWidth = width || 800
  const viewHeight = height || 500
  const boxWidth = Math.max(1, maxX - minX)
  const boxHeight = Math.max(1, maxY - minY)
  const fit = Math.min(viewWidth / boxWidth, viewHeight / boxHeight)
  const target = 0.72
  const zoom = Math.max(1, target / Math.max(1e-6, fit))
  const scale = fit * zoom
  const halfWidth = (viewWidth / 2) / scale
  const halfHeight = (viewHeight / 2) / scale
  return {
    zoom,
    center: [minX - SKILL_LAYER_LABEL_OFFSET_X - 24 + halfWidth, minY + halfHeight],
  }
}

export function getNodeRadius(node: GraphNode, showMasteryWave: boolean): number {
  const symbolSize = Math.max(30, Math.min(70, 20 + (node.degree || 0) * 3))
  return symbolSize * (showMasteryWave ? 0.48 : 0.5)
}

/** 名字碰撞剔除（贪心）：返回应隐藏的节点 id；DOM 显示由叠加层消费。 */
export function cullNameCandidates(candidates: NameCandidate[]): Set<string> {
  const culled = new Set<string>()
  const sorted = [...candidates].sort((a, b) => a.priority - b.priority || a.y - b.y || a.x - b.x)
  const occupied = new Map<number, Array<[number, number]>>()
  for (const candidate of sorted) {
    const band = Math.round(candidate.y / 34)
    const intervals = occupied.get(band) || []
    const left = candidate.x - candidate.width / 2 - 4
    const right = candidate.x + candidate.width / 2 + 4
    if (intervals.some(([intervalLeft, intervalRight]) => left < intervalRight && intervalLeft < right)) {
      culled.add(candidate.id)
      continue
    }
    intervals.push([left, right])
    occupied.set(band, intervals)
  }
  return culled
}

export function graphCoordinateSignature(
  positions: Map<string, [number, number]>,
  zoom: number,
): string {
  let signature = ''
  for (const [nodeId, point] of positions) {
    signature += `${nodeId}:${Math.round(point[0] * 2)},${Math.round(point[1] * 2)};`
  }
  return `${signature}@${Math.round(zoom * 100) / 100}`
}

/** 边分级降噪：骨架/依赖/引用三种基础强度，技能树锁定目标降为灰虚线。 */
export function edgeVisualStyle(
  edge: { relationship_name: string },
  meta: { skill: boolean; lockedTarget: boolean; allEdges: boolean },
): EdgeVisualStyle {
  const relationName = edge.relationship_name.trim()
  const isDependency = DEPENDENCY_RELATIONS.has(relationName)
  const isStructural = relationName === '包含'
  let baseWidth = isStructural ? 1.2 : isDependency ? 2.0 : 1.5
  let baseOpacity = isStructural ? 0.14 : isDependency ? 0.34 : 0.22
  let color = getRelationColor(edge)
  let dashed = ''
  if (meta.skill && isDependency) {
    if (meta.lockedTarget) {
      color = '#94A3B8'
      baseWidth = 1.4
      baseOpacity = meta.allEdges ? 0.2 : 0.1
      dashed = '6 5'
    } else {
      baseOpacity = meta.allEdges ? 0.34 : 0.15
    }
  }
  return { baseWidth, baseOpacity, color, dashed, isStructural, isDependency }
}
