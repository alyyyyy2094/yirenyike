<template>
  <div class="kg-chart-shell">
    <div ref="chartRef" class="kg-chart-2d" />
    <svg ref="edgeOverlayRef" class="kg-edge-overlay" aria-hidden="true" />
    <div ref="waveOverlayRef" class="kg-wave-overlay" aria-hidden="true" />
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import * as echarts from 'echarts'
import type { GraphData, GraphEdge, GraphNode } from '@/api/knowledge'
import { TYPE_COLORS } from '@/constants/knowledgeColors'
import { computeClusterLayout } from '@/utils/kgHierarchy'
import { computeSkillTreeLayout, SKILL_LAYER_LABEL_OFFSET_X } from '@/utils/skillTree'

interface ChartNodePayload {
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

const props = defineProps<{
  data: GraphData
  showLabels: boolean
  activeTypes?: Set<string>
  showMasteryWave?: boolean
  /** force=力导向（默认，小图/子图）；cluster=章节聚簇确定性布局（全图总览）；
   *  skill=依赖分层拓扑布局（技能树视图） */
  layoutMode?: 'force' | 'cluster' | 'skill'
  /** 搜索命中等焦点节点：名字常显（标签分级的一部分） */
  focusNodeId?: string | null
}>()

const emit = defineEmits<{
  nodeClick: [node: GraphNode]
  nodeDblClick: [node: GraphNode]
}>()

const chartRef = ref<HTMLElement>()
const edgeOverlayRef = ref<SVGSVGElement>()
const waveOverlayRef = ref<HTMLElement>()
const chartInstance = shallowRef<echarts.ECharts>()
let clickTimer: ReturnType<typeof setTimeout> | null = null
let waveOverlayFrame: number | null = null
const waveOverlayNodes = new Map<string, HTMLElement>()
const edgeOverlayGroups = new Map<string, SVGGElement>()
let edgeOverlayMode: boolean | null = null
const DEPENDENCY_RELATIONS = new Set(['依赖', '前提'])
const RELATION_COLORS: Record<string, string> = {
  使用: '#A78BFA',
  属于: '#F59E0B',
  应用: '#34D399',
  基于: '#F97316',
  实现: '#F472B6',
  组成部分: '#94A3B8',
}

function getRelationColor(edge: { relationship_name: string }): string {
  const relationName = edge.relationship_name.trim()
  if (DEPENDENCY_RELATIONS.has(relationName)) return '#38BDF8'
  return RELATION_COLORS[relationName] || '#94A3B8'
}

// 掌握度档位色（方向一"图谱按我染色"）：灰=未学 / 红=薄弱 / 黄=进行中 / 绿=已掌握
const MASTERY_BAND = {
  none: '#94A3B8',
  weak: '#EF4444',
  mid: '#F59E0B',
  good: '#10B981',
} as const

function masteryBandColor(mastery: number | null | undefined): string {
  if (mastery == null) return MASTERY_BAND.none
  if (mastery < 0.3) return MASTERY_BAND.weak
  if (mastery < 0.7) return MASTERY_BAND.mid
  return MASTERY_BAND.good
}

// ── 标签分级（可视化降噪第一批）────────────────────────────────
// 大图只给三类节点常显名字：枢纽（度数前 10%）、薄弱（有记录且 <0.3）、
// 焦点（搜索命中/hover）；其余节点 hover 才出名字。小图（≤30 节点）全显。
let currentLabelTier = new Set<string>()
let hoveredNodeId: string | null = null
// 前置链路（可视化第三批）：焦点节点沿"依赖/前置"边的上游回溯
let dependencyChainNodes = new Set<string>()
let dependencyChainEdges = new Set<string>()

const CHAIN_MAX_NODES = 12
const CHAIN_MAX_DEPTH = 6

/** 前置链路回溯：从焦点节点沿"依赖/前提"边向上游走（回答"要先经过什么"）——
 *  链上边点亮、节点名字常显；深度 6 层、上限 12 节点防枢纽节点点亮半个图 */
function computeDependencyChain(nodes: GraphNode[], edges: GraphEdge[]): { nodeIds: Set<string>; edgeKeys: Set<string> } {
  const nodeIds = new Set<string>()
  const edgeKeys = new Set<string>()
  if (!props.focusNodeId) return { nodeIds, edgeKeys }
  const visible = new Set(nodes.map(n => n.id))
  const incoming = new Map<string, Array<{ source: string; rel: string }>>()
  for (const e of edges) {
    const rel = e.relationship_name.trim()
    if (!DEPENDENCY_RELATIONS.has(rel)) continue
    if (!visible.has(e.source) || !visible.has(e.target)) continue
    const arr = incoming.get(e.target) || []
    arr.push({ source: e.source, rel })
    incoming.set(e.target, arr)
  }
  const visited = new Set<string>([props.focusNodeId])
  let frontier: string[] = [props.focusNodeId]
  let depth = 0
  while (frontier.length && depth < CHAIN_MAX_DEPTH && nodeIds.size < CHAIN_MAX_NODES) {
    const next: string[] = []
    for (const nodeId of frontier) {
      for (const { source, rel } of incoming.get(nodeId) || []) {
        if (visited.has(source)) continue
        visited.add(source)
        nodeIds.add(source)
        edgeKeys.add(`${source}->${nodeId}:${rel}`)
        next.push(source)
        if (nodeIds.size >= CHAIN_MAX_NODES) break
      }
      if (nodeIds.size >= CHAIN_MAX_NODES) break
    }
    frontier = next
    depth += 1
  }
  return { nodeIds, edgeKeys }
}

function computeLabelTier(nodes: GraphNode[], extraIds?: Set<string>): Set<string> {
  const tier = new Set<string>()
  if (props.focusNodeId) tier.add(props.focusNodeId)
  if (extraIds) for (const id of extraIds) tier.add(id)
  if (nodes.length <= 30) {
    for (const n of nodes) tier.add(n.id)
    return tier
  }
  const sorted = [...nodes].sort((a, b) => (b.degree || 0) - (a.degree || 0))
  const hubCount = Math.max(8, Math.round(nodes.length * 0.1))
  for (const n of sorted.slice(0, hubCount)) tier.add(n.id)
  for (const n of nodes) {
    if (n.mastery != null && n.mastery < 0.3) tier.add(n.id)
  }
  return tier
}

function waveNameVisible(nodeId: string): boolean {
  return props.showLabels || currentLabelTier.has(nodeId) || hoveredNodeId === nodeId
}

/** hover 态直接切换单个水球名字（布局静止停帧后帧循环不会刷新 DOM） */
function setWaveNameDisplay(nodeId: string | null) {
  if (!nodeId) return
  const overlayNode = waveOverlayNodes.get(nodeId)
  const name = overlayNode?.querySelector('.kg-wave-name') as HTMLElement | null
  if (name) name.style.display = waveNameVisible(nodeId) ? '' : 'none'
}

/** 水球模式下球体近乎透明，文字浮在画布上——浅色主题下白色不可读。
 *  canvas 无法解析 CSS 变量，渲染时读主题令牌计算值。 */
function themeTextColor(): string {
  const v = getComputedStyle(document.documentElement).getPropertyValue('--text-primary').trim()
  return v || '#94a3b8'
}

function buildChartNode(node: GraphNode, tier: Set<string>): ChartNodePayload {
  const mastery = Math.max(0, Math.min(1, node.mastery || 0))
  const symbolSize = Math.max(30, Math.min(70, 20 + (node.degree || 0) * 3))
  const percentText = `${Math.round(mastery * 100)}%`
  const nameGap = 4
  const nameLineHeight = 15
  const percentLineHeight = Math.round(symbolSize)
  // 标签分级：名字仅对分级节点（或"标签"开关全开）显示，百分比恒显示
  const showName = props.showLabels || tier.has(node.id)
  // 技能树模式：前置未掌握的未学节点 🔒 前缀（锁定语义见 utils/skillTree.ts）
  const displayName = node.locked ? `🔒 ${node.name}` : node.name

  // 水球模式对章/知识点统一生效，水色按掌握档位（区别于节点类型色）；
  // 未学过（mastery=null）呈灰色空球——档位说明见 KnowledgeExplore 图例
  const waveMode = props.showMasteryWave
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
          color: waveMode ? themeTextColor() : '#fff',
          fontSize: Math.max(14, Math.min(24, Math.round(symbolSize * 0.34))),
          fontWeight: 700,
          align: 'center',
          lineHeight: percentLineHeight,
          textShadowBlur: 8,
          textShadowColor: 'rgba(15, 23, 42, 0.35)',
        },
        name: {
          color: waveMode ? themeTextColor() : '#334155',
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

function initChart() {
  if (!chartRef.value) return

  // 显式 2x 渲染：Windows 125%/150% 显示缩放下 1:1 画布会被拉伸发糊
  const dpr = Math.max(window.devicePixelRatio || 1, 2)
  chartInstance.value = echarts.init(chartRef.value, undefined, { devicePixelRatio: dpr })
  // 拖拽/滚轮缩放会改变节点像素坐标——停帧状态下据此唤醒叠加层同步
  chartInstance.value.on('graphRoam', () => {
    overlayLastSignature = ''
    scheduleOverlayUpdate()
  })
  chartInstance.value.on('click', (params: any) => {
    if (params.dataType === 'node' && params.data.rawNode) {
      if (clickTimer) clearTimeout(clickTimer)
      clickTimer = setTimeout(() => {
        clickTimer = null
        emit('nodeClick', params.data.rawNode)
      }, 220)
    }
  })
  chartInstance.value.on('dblclick', (params: any) => {
    if (params.dataType === 'node' && params.data.rawNode) {
      if (clickTimer) {
        clearTimeout(clickTimer)
        clickTimer = null
      }
      emit('nodeDblClick', params.data.rawNode)
    }
  })
  // hover 聚焦（focus+context）：点亮邻接边、其余边进一步压暗；水球名字临时显示
  chartInstance.value.on('mouseover', (params: any) => {
    if (params.dataType !== 'node') return
    hoveredNodeId = params.data?.id != null ? String(params.data.id) : null
    applyEdgeFocus()
    setWaveNameDisplay(hoveredNodeId)
  })
  chartInstance.value.on('mouseout', (params: any) => {
    if (params.dataType !== 'node') return
    const id = params.data?.id != null ? String(params.data.id) : null
    if (hoveredNodeId === id) hoveredNodeId = null
    applyEdgeFocus()
    setWaveNameDisplay(id)
  })
  // 视图变化的兜底唤醒：滚轮/拖拽走 graphRoam，但工具栏放大/缩小/重置与任何程序化
  // setOption 只触发图表重绘、不触发 graphRoam——不挂这里，叠加层会停在旧坐标，
  // 放大后"鼠标悬停/点击命中的是左边的知识点"（坐标已变、水球没动）。
  chartInstance.value.on('rendered', () => {
    scheduleOverlayUpdate()
  })

  updateChart()
}

function updateChart() {
  if (!chartInstance.value || !props.data) return

  const filteredNodes = props.data.nodes.filter(node => (
    !props.activeTypes || props.activeTypes.size === 0 || props.activeTypes.has(node.type)
  ))
  const nodeIds = new Set(filteredNodes.map(node => node.id))
  const filteredEdges = props.data.edges.filter(edge => (
    nodeIds.has(edge.source) && nodeIds.has(edge.target)
  ))

  // 标签分级集合 + 前置链路 + 确定性布局：大图（≥12 节点）按模式走聚簇（全图总览）
  // 或依赖分层（技能树）；小图确定性布局无意义，回退力导向
  const chain = computeDependencyChain(filteredNodes, filteredEdges)
  dependencyChainNodes = chain.nodeIds
  dependencyChainEdges = chain.edgeKeys
  currentLabelTier = computeLabelTier(filteredNodes, dependencyChainNodes)
  const useDeterministic = (props.layoutMode === 'cluster' || props.layoutMode === 'skill')
    && filteredNodes.length >= 12
  const skillLayout = useDeterministic && props.layoutMode === 'skill'
    ? computeSkillTreeLayout(props.data)
    : null
  const layoutPositions = useDeterministic
    ? (skillLayout ? skillLayout.positions
      : computeClusterLayout({ nodes: filteredNodes, edges: filteredEdges, stats: props.data.stats }))
    : null

  const nodes: ChartNodePayload[] = filteredNodes.map(node => {
    const payload = buildChartNode(node, currentLabelTier)
    const pos = layoutPositions?.get(node.id)
    return pos ? { ...payload, x: pos.x, y: pos.y } : payload
  })
  // 技能树层标签伪节点：行带左侧"章名 · N 点"（无 rawNode，点击不外发事件）
  if (skillLayout && skillLayout.layerCount > 0) {
    const xs = [...skillLayout.positions.values()].map(p => p.x)
    const minX = xs.length ? Math.min(...xs) : 0
    skillLayout.layerLabels.forEach((label, i) => {
      nodes.push({
        id: `__skill_layer_${i}`,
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
              color: themeTextColor(),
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
      })
    })
  }
  const links = filteredEdges.map(edge => {
    const relationName = edge.relationship_name.trim()
    return {
      source: edge.source,
      target: edge.target,
      value: relationName,
      // 边统一由下层 SVG 绘制，ECharts 仅保留 links 参与力导布局。
      symbol: ['none', 'none'],
      symbolSize: [0, 0],
      lineStyle: { opacity: 0 },
    }
  })

  // 技能树初始视图（2026-10-13 用户要求）：**不做"全图 fit"**——ECharts graph 默认把整图
  // 等比缩放进视口，227 个知识点会缩成一坨；改为放大到**可读比例**并从**左上角（第1章一带）**
  // 开始，用户可滚轮缩放 / 拖拽平移。其余视图（章节钻取/总览/子图）仍走默认 fit。
  let skillView: { zoom: number; center: [number, number] } | null = null
  if (skillLayout && layoutPositions) {
    const pts = [...layoutPositions.values()]
    if (pts.length) {
      const minX = Math.min(...pts.map(p => p.x))
      const maxX = Math.max(...pts.map(p => p.x))
      const minY = Math.min(...pts.map(p => p.y))
      const maxY = Math.max(...pts.map(p => p.y))
      const vw = chartInstance.value.getWidth() || 800
      const vh = chartInstance.value.getHeight() || 500
      const bw = Math.max(1, maxX - minX)
      const bh = Math.max(1, maxY - minY)
      const fit = Math.min(vw / bw, vh / bh) // ECharts 默认 fit 到视口的比例
      const TARGET = 0.72 // 目标缩放：相邻球间距 ≈ CELL(~132)×0.72 ≈ 95px，可读
      const zoom = Math.max(1, TARGET / Math.max(1e-6, fit))
      const scale = fit * zoom // 实际比例
      const halfW = (vw / 2) / scale
      const halfH = (vh / 2) / scale
      // 起点靠左上角，并让出左侧"章名 · N 点"标签的空间
      skillView = {
        zoom,
        center: [minX - SKILL_LAYER_LABEL_OFFSET_X - 24 + halfW, minY + halfH],
      }
    }
  }

  chartInstance.value.setOption({
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      formatter: (params: any) => (
        params.dataType === 'node' ? params.data.name : (params.data.value || '')
      ),
    },
    series: [
      {
        type: 'graph',
        layout: layoutPositions ? 'none' : 'force',
        data: nodes,
        links,
        roam: true,
        // 技能树初始视图（放大到可读比例 + 左上角起点），其余视图不设（默认 fit）
        ...(skillView ? { zoom: skillView.zoom, center: skillView.center } : {}),
        // 聚簇布局坐标已定（layout:'none'），力导参数仅 force 模式携带
        ...(layoutPositions ? {} : {
          force: {
            repulsion: 800,
            edgeLength: 200,
            gravity: 0.1,
          },
        }),
        emphasis: {
          ...(props.showMasteryWave
            ? { focus: 'none' as const }
            : { focus: 'adjacency' as const }),
          lineStyle: { width: 0, opacity: 0 },
          // hover 时名字恒显示（标签分级之外的兜底通道），纯文本避免 rich 标签未定义
          label: {
            show: true,
            formatter: (params: any) => params?.data?.name || '',
          },
        },
        edgeLabel: {
          show: false,
          formatter: (params: any) => params.data?.value || '',
        },
      },
    ],
  })
  hoveredNodeId = null
  applyEdgeFocus()
  scheduleOverlayUpdate()
}

function createWaveOverlayNode(node: GraphNode, symbolSize: number): HTMLElement {
  const hasMastery = typeof node.mastery === 'number'
  const mastery = hasMastery ? Math.max(0, Math.min(1, node.mastery as number)) : 0
  const waveTop = Math.round((1 - mastery) * 100)
  const bandColor = masteryBandColor(node.mastery)
  const ringColor = hasMastery ? '#ffffff' : MASTERY_BAND.none
  const percentText = hasMastery ? `${Math.round(mastery * 100)}%` : '未学'
  const clipId = `wave-${encodeURIComponent(node.id).replace(/%/g, '')}`
  const wrapper = document.createElement('div')
  wrapper.className = 'kg-wave-node'
  wrapper.dataset.nodeId = node.id
  // 签名含 locked 与 chapterColor：技能树开关切换 / 章色注入时叠加层缓存失效重建
  // （重建即触发入场动画——解锁瞬间与切换视图都有可见过渡）
  wrapper.dataset.signature = `${node.mastery ?? 'na'}:${node.degree ?? 0}:${node.locked ? 1 : 0}:${node.chapterColor ?? ''}`
  wrapper.style.width = `${symbolSize}px`
  wrapper.style.height = `${symbolSize + 36}px`

  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('viewBox', '0 0 100 100')
  svg.setAttribute('width', `${symbolSize}`)
  svg.setAttribute('height', `${symbolSize}`)
  svg.classList.add('kg-wave-svg')
  svg.innerHTML = `
    <defs><clipPath id="${clipId}"><circle cx="50" cy="50" r="44" /></clipPath></defs>
    <circle cx="50" cy="50" r="46" fill="${bandColor}" opacity="0.22" />
    <circle cx="50" cy="50" r="44" fill="#0f172a" opacity="0.72" />
    <g clip-path="url(#${clipId})">
      <rect x="0" y="${waveTop}" width="100" height="${100 - waveTop}" fill="${bandColor}" opacity="0.9" />
      <path class="kg-wave-motion" d="M0 ${waveTop + 2} Q25 ${waveTop - 6} 50 ${waveTop + 2} T100 ${waveTop + 2} V100 H0 Z" fill="${bandColor}" opacity="0.82" />
      <path d="M0 ${waveTop + 8} Q25 ${waveTop} 50 ${waveTop + 8} T100 ${waveTop + 8}" fill="none" stroke="#fff" stroke-opacity="0.42" stroke-width="2" />
    </g>
    <circle cx="50" cy="50" r="44" fill="none" stroke="${ringColor}" stroke-opacity="0.8" stroke-width="2" />
    <circle class="kg-wave-pulse" cx="50" cy="50" r="48" fill="none" stroke="${bandColor}" stroke-opacity="0.32" stroke-width="2" />
    <text x="50" y="57" text-anchor="middle" class="kg-wave-percent">${percentText}</text>
  `
  wrapper.appendChild(svg)

  const name = document.createElement('div')
  name.className = 'kg-wave-name'
  name.textContent = node.locked ? `🔒 ${node.name}` : node.name
  name.style.display = waveNameVisible(node.id) ? '' : 'none'
  wrapper.appendChild(name)

  // 技能树视图章归属标注（M2）：名字上方色点 = 所属顶层章（悬停看章名）
  if (node.chapterColor) {
    const dot = document.createElement('span')
    dot.className = 'kg-wave-chapter-dot'
    dot.style.background = node.chapterColor
    if (node.chapterName) dot.title = node.chapterName
    wrapper.insertBefore(dot, name)
  }
  return wrapper
}

function clearWaveOverlayNodes() {
  waveOverlayNodes.clear()
  if (waveOverlayRef.value) waveOverlayRef.value.replaceChildren()
}

function clearEdgeOverlay() {
  edgeOverlayGroups.clear()
  edgeOverlayMode = null
  if (edgeOverlayRef.value) edgeOverlayRef.value.replaceChildren()
}

function clearOverlays() {
  if (waveOverlayFrame !== null) {
    cancelAnimationFrame(waveOverlayFrame)
    waveOverlayFrame = null
  }
  clearWaveOverlayNodes()
  clearEdgeOverlay()
}

function collectGraphPositions(): Map<string, [number, number]> {
  const positions = new Map<string, [number, number]>()
  if (!chartInstance.value) return positions
  const seriesModel = (chartInstance.value as any).getModel?.().getSeriesByIndex(0) as any
  const data = seriesModel?.getData?.()
  if (!data) return positions

  for (let index = 0; index < data.count(); index += 1) {
    const graphic = data.getItemGraphicEl(index) as any
    const layout = data.getItemLayout(index) as [number, number] | undefined
    const point = graphic?.transformCoordToGlobal?.(0, 0) || layout
    if (!point || !Number.isFinite(point[0]) || !Number.isFinite(point[1])) continue
    positions.set(String(data.getId(index)), [point[0], point[1]])
  }
  return positions
}

function updateWaveOverlayPositions(positions: Map<string, [number, number]>) {
  if (!props.showMasteryWave || !waveOverlayRef.value) return

  const nodeMap = new Map(props.data.nodes.map(node => [node.id, node]))
  const activeIds = new Set<string>()
  for (const [nodeId, point] of positions) {
    const node = nodeMap.get(nodeId)
    // 章/知识点统一水球化（buildChartNode 已将节点设为透明），漏画任何一类都会隐身
    if (!node) continue
    activeIds.add(nodeId)

    const signature = `${node.mastery ?? 'na'}:${node.degree ?? 0}:${node.locked ? 1 : 0}:${node.chapterColor ?? ''}`
    let overlayNode = waveOverlayNodes.get(nodeId)
    if (!overlayNode || overlayNode.dataset.signature !== signature) {
      overlayNode?.remove()
      const symbolSize = Math.max(30, Math.min(70, 20 + (node.degree || 0) * 3))
      overlayNode = createWaveOverlayNode(node, symbolSize)
      waveOverlayNodes.set(nodeId, overlayNode)
      waveOverlayRef.value.appendChild(overlayNode)
    }
    const name = overlayNode.querySelector('.kg-wave-name') as HTMLElement | null
    if (name) name.style.display = waveNameVisible(nodeId) ? '' : 'none'
    // 定位的是水波纹圆本身，而不是包含下方名称的整个容器，保证边的中心线
    // 与节点视觉圆心重合。
    const symbolSize = Math.max(30, Math.min(70, 20 + (node.degree || 0) * 3))
    overlayNode.style.transform = `translate(${point[0] - symbolSize / 2}px, ${point[1] - symbolSize / 2}px)`
  }

  for (const [nodeId, overlayNode] of waveOverlayNodes) {
    if (!activeIds.has(nodeId)) {
      overlayNode.remove()
      waveOverlayNodes.delete(nodeId)
    }
  }
}

function createEdgeOverlayGroup(edge: { source: string; target: string; relationship_name: string }): SVGGElement {
  const relationColor = getRelationColor(edge)
  const relationName = edge.relationship_name.trim()
  const isDependency = DEPENDENCY_RELATIONS.has(relationName)
  const isStructural = relationName === '包含'

  // 边分级降噪（可视化第一批）："包含"=章节树骨架，灰细线几乎隐入背景；
  // 依赖/前提=语义边稍强；其余引用边次之。全局发光撤除——glow 仅在
  // hover 邻域（applyEdgeFocus）点亮，763 条 blur 光晕叠加的"发糊"由此消除。
  const baseWidth = isStructural ? 1.2 : isDependency ? 2.0 : 1.5
  const baseOpacity = isStructural ? 0.14 : isDependency ? 0.34 : 0.22

  const group = document.createElementNS('http://www.w3.org/2000/svg', 'g')
  group.classList.add('kg-edge-group')
  group.dataset.source = edge.source
  group.dataset.target = edge.target
  group.dataset.relation = relationName
  group.dataset.baseWidth = String(baseWidth)
  group.dataset.baseOpacity = String(baseOpacity)

  const glow = document.createElementNS('http://www.w3.org/2000/svg', 'line')
  glow.classList.add('kg-edge-glow')
  glow.setAttribute('stroke', relationColor)
  glow.setAttribute('stroke-width', '9')
  glow.setAttribute('stroke-linecap', 'round')
  glow.setAttribute('opacity', '0')

  const line = document.createElementNS('http://www.w3.org/2000/svg', 'line')
  line.classList.add('kg-edge-core')
  line.setAttribute('stroke', relationColor)
  line.setAttribute('stroke-width', String(baseWidth))
  line.setAttribute('stroke-linecap', 'round')
  line.setAttribute('opacity', String(baseOpacity))

  const arrow = document.createElementNS('http://www.w3.org/2000/svg', 'polygon')
  arrow.classList.add('kg-edge-arrow')
  arrow.setAttribute('fill', relationColor)
  arrow.setAttribute('opacity', '0.6')
  if (isStructural) arrow.setAttribute('display', 'none')

  group.append(glow, line, arrow)
  return group
}

/** hover 聚焦 + 前置链路：hover 邻接边最强（glow+加粗提亮），焦点节点的
 *  前置链路边次强（回答"要先经过什么"），hover 时其余边压暗到基础态四成 */
function applyEdgeFocus() {
  for (const group of edgeOverlayGroups.values()) {
    const glow = group.children[0] as SVGLineElement
    const line = group.children[1] as SVGLineElement
    const arrow = group.children[2] as SVGPolygonElement
    if (!glow || !line || !arrow) continue
    const baseWidth = Number(group.dataset.baseWidth || 1.5)
    const baseOpacity = Number(group.dataset.baseOpacity || 0.22)
    const source = group.dataset.source
    const target = group.dataset.target
    const active = hoveredNodeId != null && (source === hoveredNodeId || target === hoveredNodeId)
    const dimmed = hoveredNodeId != null && !active
    const inChain = dependencyChainEdges.has(`${source}->${target}:${group.dataset.relation}`)
    if (active) {
      glow.setAttribute('opacity', '0.3')
      line.setAttribute('stroke-width', String(baseWidth * 1.5 + 0.6))
      line.setAttribute('opacity', String(Math.min(0.95, baseOpacity * 3 + 0.25)))
      if (arrow.getAttribute('display') !== 'none') arrow.setAttribute('opacity', '1')
    } else if (inChain && !dimmed) {
      glow.setAttribute('opacity', '0.2')
      line.setAttribute('stroke-width', String(baseWidth * 1.2 + 0.3))
      line.setAttribute('opacity', String(Math.min(0.8, baseOpacity * 2.5 + 0.2)))
      if (arrow.getAttribute('display') !== 'none') arrow.setAttribute('opacity', '0.9')
    } else {
      glow.setAttribute('opacity', '0')
      line.setAttribute('stroke-width', String(baseWidth))
      line.setAttribute('opacity', String(baseOpacity * (dimmed ? (inChain ? 0.7 : 0.45) : 1)))
      if (arrow.getAttribute('display') !== 'none') {
        arrow.setAttribute('opacity', dimmed ? (inChain ? '0.6' : '0.28') : '0.6')
      }
    }
  }
}

function getNodeRadius(node: GraphNode): number {
  const symbolSize = Math.max(30, Math.min(70, 20 + (node.degree || 0) * 3))
  // 水波纹的外圈比主体圆略小。
  return symbolSize * (props.showMasteryWave ? 0.48 : 0.5)
}

function updateEdgeOverlayPositions(positions: Map<string, [number, number]>) {
  if (!edgeOverlayRef.value) return

  const currentMode = Boolean(props.showMasteryWave)
  if (edgeOverlayMode !== null && edgeOverlayMode !== currentMode) clearEdgeOverlay()
  edgeOverlayMode = currentMode

  const activeEdgeIds = new Set<string>()
  const nodeMap = new Map(props.data.nodes.map(node => [node.id, node]))
  for (const edge of props.data.edges) {
    const source = positions.get(edge.source)
    const target = positions.get(edge.target)
    const sourceNode = nodeMap.get(edge.source)
    const targetNode = nodeMap.get(edge.target)
    if (!source || !target || !sourceNode || !targetNode || edge.source === edge.target) continue

    const [x1, y1] = source
    const [x2, y2] = target
    const dx = x2 - x1
    const dy = y2 - y1
    const length = Math.sqrt(dx * dx + dy * dy)
    if (length <= 1) continue
    const ux = dx / length
    const uy = dy / length
    const sourceRadius = getNodeRadius(sourceNode)
    const targetRadius = getNodeRadius(targetNode)
    if (length <= sourceRadius + targetRadius) continue

    // 按中心连线与两个节点圆的交点裁切，避免箭头尖端落到节点内部。
    const startX = x1 + ux * sourceRadius
    const startY = y1 + uy * sourceRadius
    const endX = x2 - ux * targetRadius
    const endY = y2 - uy * targetRadius
    const edgeId = `${edge.source}->${edge.target}:${edge.relationship_name}`
    activeEdgeIds.add(edgeId)
    let group = edgeOverlayGroups.get(edgeId)
    if (!group) {
      group = createEdgeOverlayGroup(edge)
      edgeOverlayGroups.set(edgeId, group)
      edgeOverlayRef.value.appendChild(group)
    }

    const arrowSize = 9
    const side = 4.5
    const bx = endX - ux * arrowSize
    const by = endY - uy * arrowSize
    const p1 = `${endX},${endY}`
    const p2 = `${bx - uy * side},${by + ux * side}`
    const p3 = `${bx + uy * side},${by - ux * side}`

    const glow = group.children[0] as SVGLineElement
    const line = group.children[1] as SVGLineElement
    const arrow = group.children[2] as SVGPolygonElement
    for (const element of [glow, line]) {
      element.setAttribute('x1', String(startX))
      element.setAttribute('y1', String(startY))
      element.setAttribute('x2', String(endX))
      element.setAttribute('y2', String(endY))
    }
    arrow.setAttribute('points', `${p1} ${p2} ${p3}`)
  }

  for (const [edgeId, group] of edgeOverlayGroups) {
    if (!activeEdgeIds.has(edgeId)) {
      group.remove()
      edgeOverlayGroups.delete(edgeId)
    }
  }
  // 新建分组带上当前 hover 态（布局更新期间悬停不丢聚焦）
  applyEdgeFocus()
}

function scheduleOverlayUpdate() {
  if (!chartInstance.value) return
  if (waveOverlayFrame !== null) return
  waveOverlayFrame = requestAnimationFrame(updateOverlayFrame)
}

/** 视图变化后强制叠加层重算一次（清指纹 + 调度）。
 *  工具栏放大/缩小/重置走 setOption，不触发 graphRoam，必须显式唤醒。 */
function resyncOverlay() {
  overlayLastSignature = ''
  overlayIdleFrames = 0
  scheduleOverlayUpdate()
}

// 坐标指纹（0.5px 精度）：布局静止或亚像素抖动时跳过 DOM 重写，
// 连续空闲约 0.75s 后彻底停帧（原来是无休止的 60fps 循环，页面常驻卡顿的主因）
let overlayLastSignature = ''
let overlayIdleFrames = 0

function updateOverlayFrame() {
  waveOverlayFrame = null
  const positions = collectGraphPositions()

  let signature = ''
  for (const [nodeId, point] of positions) {
    signature += `${nodeId}:${Math.round(point[0] * 2)},${Math.round(point[1] * 2)};`
  }
  if (signature === overlayLastSignature) {
    overlayIdleFrames += 1
    if (overlayIdleFrames < 45) scheduleOverlayUpdate()
    return
  }
  overlayLastSignature = signature
  overlayIdleFrames = 0

  if (props.showMasteryWave) updateWaveOverlayPositions(positions)
  else clearWaveOverlayNodes()
  updateEdgeOverlayPositions(positions)
  scheduleOverlayUpdate()
}

function handleResize() {
  chartInstance.value?.resize()
  overlayLastSignature = ''  // 尺寸变化后坐标全部失效，强制重写叠加层
  scheduleOverlayUpdate()
}

watch(
  () => [props.data, props.showLabels, props.activeTypes, props.showMasteryWave, props.layoutMode, props.focusNodeId],
  () => {
    updateChart()
    overlayLastSignature = ''  // 数据/标签开关变化后强制重写一次叠加层
    scheduleOverlayUpdate()
  },
  { deep: true },
)

onMounted(() => {
  initChart()
  scheduleOverlayUpdate()
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  if (clickTimer) clearTimeout(clickTimer)
  clearOverlays()
  if (chartInstance.value) {
    chartInstance.value.dispose()
  }
  window.removeEventListener('resize', handleResize)
})

defineExpose({
  zoomIn: () => {
    if (!chartInstance.value) return
    const option = chartInstance.value.getOption() as any
    if (option?.series?.[0]) {
      const currentZoom = option.series[0].zoom || 1
      chartInstance.value.setOption({ series: [{ zoom: currentZoom * 1.2 }] })
      resyncOverlay()
    }
  },
  zoomOut: () => {
    if (!chartInstance.value) return
    const option = chartInstance.value.getOption() as any
    if (option?.series?.[0]) {
      const currentZoom = option.series[0].zoom || 1
      chartInstance.value.setOption({ series: [{ zoom: currentZoom / 1.2 }] })
      resyncOverlay()
    }
  },
  resetView: () => {
    if (!chartInstance.value) return
    // 技能树：重置回"可读初始视图"（放大 + 左上角），而非全图 fit
    if (props.layoutMode === 'skill') {
      updateChart()
      return
    }
    chartInstance.value.setOption({ series: [{ zoom: 1, center: null }] })
    resyncOverlay()
  },
})
</script>

<style scoped>
.kg-chart-shell {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 500px;
}
.kg-chart-2d {
  position: relative;
  width: 100%;
  height: 100%;
  background: transparent;
  z-index: 1;
}
:deep(.kg-edge-overlay) {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  overflow: visible;
  pointer-events: none;
  z-index: 0;
}
:deep(.kg-edge-group) {
  pointer-events: none;
}
:deep(.kg-edge-glow) {
  fill: none;
  stroke-linecap: round;
  filter: blur(4px);
}
:deep(.kg-edge-core) {
  fill: none;
  stroke-linecap: round;
}
:deep(.kg-edge-arrow) {
  opacity: 0.96;
}
:deep(.kg-wave-overlay) {
  position: absolute;
  inset: 0;
  overflow: visible;
  pointer-events: none;
  z-index: 2;
}
:deep(.kg-wave-node) {
  position: absolute;
  display: flex;
  flex-direction: column;
  align-items: center;
  pointer-events: none;
  will-change: transform;
  /* wrapper 的 transform 被 JS 内联 translate 定位占用，入场动画拆两处：
     容器只淡入，缩放放内层 svg（不碰定位） */
  animation: kg-wave-fade 0.45s ease;
}
:deep(.kg-wave-svg) {
  display: block;
  overflow: visible;
  flex: none;
  animation: kg-wave-in 0.45s ease;
  transform-origin: center 42%;
}
:deep(.kg-wave-chapter-dot) {
  width: 7px;
  height: 7px;
  margin-bottom: 2px;
  border-radius: 50%;
  box-shadow: 0 0 4px rgba(15, 23, 42, 0.45);
}
@keyframes kg-wave-fade {
  from { opacity: 0; }
  to { opacity: 1; }
}
@keyframes kg-wave-in {
  from { transform: scale(0.72); }
  to { transform: scale(1); }
}
@media (prefers-reduced-motion: reduce) {
  :deep(.kg-wave-node),
  :deep(.kg-wave-svg) { animation: none; }
}
:deep(.kg-wave-percent) {
  fill: #fff;
  font-size: 25px;
  font-weight: 700;
  font-family: Arial, sans-serif;
  paint-order: stroke;
  stroke: rgba(15, 23, 42, 0.35);
  stroke-width: 1.5px;
}
:deep(.kg-wave-name) {
  max-width: 150px;
  margin-top: 2px;
  /* 球下方名字直接浮在画布上，跟主题字色走（球内白字有深色衬底不受影响） */
  color: var(--text-primary);
  font-size: 12px;
  font-weight: 700;
  line-height: 15px;
  text-align: center;
  white-space: normal;
  text-shadow: 0 0 2px rgba(255, 255, 255, 0.92);
}
:deep(.kg-wave-motion) {
  transform-box: fill-box;
  transform-origin: center;
  animation: kg-wave-drift 2.8s linear infinite;
}
:deep(.kg-wave-pulse) {
  transform-box: fill-box;
  transform-origin: center;
  animation: kg-wave-pulse 2.8s ease-in-out infinite;
}
@keyframes kg-wave-drift {
  0% { transform: translateX(-8px); }
  50% { transform: translateX(8px); }
  100% { transform: translateX(-8px); }
}
@keyframes kg-wave-pulse {
  0%, 100% { transform: scale(0.96); opacity: 0.42; }
  50% { transform: scale(1.04); opacity: 0.08; }
}
</style>
