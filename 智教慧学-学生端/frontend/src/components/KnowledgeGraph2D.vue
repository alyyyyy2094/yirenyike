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
import { buildNodeBadges } from '@/utils/nodeBadges'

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
  /** 技能树模式：默认只点亮悬停/焦点前置链路相关的依赖边（其余压到近隐、锁定目标灰虚线），
   *  打开后全部按常规强度显示 */
  skillEdgesAll?: boolean
}>()

const emit = defineEmits<{
  nodeClick: [node: GraphNode]
  nodeDblClick: [node: GraphNode]
}>()

const chartRef = ref<HTMLElement>()
const edgeOverlayRef = ref<SVGSVGElement>()
const waveOverlayRef = ref<HTMLElement>()
const chartInstance = shallowRef<echarts.ECharts>()
let waveOverlayFrame: number | null = null
const waveOverlayNodes = new Map<string, HTMLElement>()
const edgeOverlayGroups = new Map<string, SVGGElement>()
let edgeOverlayMode: boolean | null = null
/** 行带掌握进度条（技能树模式）：章名标签下方的"已掌握 X/N"比例条 */
const LAYER_BAR_WIDTH = 120
let skillLayerStats: Array<{ title: string; count: number; mastered: number }> = []
const layerProgressEls = new Map<string, HTMLElement>()
/** 名字/百分比文字的可读缩放下限：低于此值叠加层进入 compact（隐藏文字，靠 hover/tooltip 兜底） */
const ZOOM_TEXT_MIN = 0.5
/** 名字碰撞剔除结果（P1 降噪）：本帧被挤掉的节点 id */
const culledWaveNames = new Set<string>()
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

// 学习状态角标（2026-10-17）：卡点/共性/到期复习计数。球体本身表达掌握度，
// 角标是并列的第二信息层——颜色避开档位色，形状（书签/层叠/刷新）区分语义。
// 角标随缩放一起缩放，但设最小 0.7 保证可读；缩得很小（compact）时只留图标去掉数字。
const ZOOM_BADGE_MIN = 0.7
const ZOOM_BADGE_MAX = 1.4

/** 叠加层缓存签名：掌握度/度数/锁定/章色/三类状态计数任一变化即重建（含角标）。
 *  抽出单一实现——历史上创建侧与检查侧签名格式不一致曾致整帧重建（2026-10-12）。 */
function waveSignature(node: GraphNode): string {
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

/** hover 态直接切换单个水球名字（布局静止停帧后帧循环不会刷新 DOM）。
 *  被碰撞剔除挤掉的名字只有 hover 自己才回来。 */
function setWaveNameDisplay(nodeId: string | null) {
  if (!nodeId) return
  const overlayNode = waveOverlayNodes.get(nodeId)
  const name = overlayNode?.querySelector('.kg-wave-name') as HTMLElement | null
  if (name) {
    name.style.display = nodeId === hoveredNodeId
      || (waveNameVisible(nodeId) && !culledWaveNames.has(nodeId))
      ? '' : 'none'
  }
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

  /** 水球层收到的滚轮/按下原样克隆转发给 zrender 监听面（viewport root，容器子元素——
   *  dispatchEvent 只在目标及其祖先触发监听，转发到容器收不到），并阻断冒泡避免双份。 */
  function forwardRoamToChart(e: Event) {
    if (!chartInstance.value) return
    e.stopPropagation()
    e.preventDefault()
    const zr = chartInstance.value.getZr() as any
    const dom: HTMLElement | undefined = zr?.painter?.getViewportRoot?.() ?? chartInstance.value.getDom()
    if (!dom) return
    if (e instanceof WheelEvent) {
      dom.dispatchEvent(new WheelEvent('wheel', {
        bubbles: false, cancelable: true,
        clientX: e.clientX, clientY: e.clientY, screenX: e.screenX, screenY: e.screenY,
        deltaX: e.deltaX, deltaY: e.deltaY, deltaZ: e.deltaZ, deltaMode: e.deltaMode,
      }))
    } else if (e instanceof MouseEvent) {
      dom.dispatchEvent(new MouseEvent(e.type, {
        bubbles: false, cancelable: true,
        clientX: e.clientX, clientY: e.clientY, screenX: e.screenX, screenY: e.screenY,
        button: e.button, buttons: e.buttons, detail: e.detail,
        altKey: e.altKey, ctrlKey: e.ctrlKey, metaKey: e.metaKey, shiftKey: e.shiftKey,
      }))
    }
  }

  // 显式 2x 渲染：Windows 125%/150% 显示缩放下 1:1 画布会被拉伸发糊
  const dpr = Math.max(window.devicePixelRatio || 1, 2)
  chartInstance.value = echarts.init(chartRef.value, undefined, { devicePixelRatio: dpr })
  // 拖拽/滚轮缩放会改变节点像素坐标——停帧状态下据此唤醒叠加层同步
  chartInstance.value.on('graphRoam', () => {
    overlayLastSignature = ''
    scheduleOverlayUpdate()
  })
  // 水球层拦截了球区域的原始事件——滚轮缩放/拖拽平移原样转发给 ECharts 容器，
  // 漫游手感与直点 canvas 一致（球不挡漫游）
  if (waveOverlayRef.value) {
    waveOverlayRef.value.addEventListener('wheel', forwardRoamToChart, { passive: false })
    waveOverlayRef.value.addEventListener('mousedown', forwardRoamToChart)
  }
  // 节点的点击/双击/悬停改由水球 DOM 层承接（球即视觉本体，见 createWaveOverlayNode）
  // ——canvas 命中测试与 DOM 叠加层是两套坐标，roam 后存在错位窗口（点 A 开 B）；
  //   DOM 交互从机制上消灭该类错位。滚轮/拖拽经 forwardRoamToChart 转发回 ECharts。
  // 视图变化的兜底唤醒：滚轮/拖拽走 graphRoam，但工具栏放大/缩小/重置与任何程序化
  // setOption 只触发图表重绘、不触发 graphRoam——不挂这里，叠加层会停在旧坐标，
  // 放大后"鼠标悬停/点击命中的是左边的知识点"（坐标已变、水球没动）。
  // 同帧优先（2026-10-14）：渲染完成回调里直接同步，交互期间叠加层与画布同一帧落位。
  chartInstance.value.on('rendered', onChartRendered)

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
  // 行带掌握进度条数据源（updateLayerProgress 消费；离开技能树模式置空即自动清除）
  skillLayerStats = skillLayout
    ? skillLayout.layerLabels.map(l => ({ title: l.title, count: l.count, mastered: l.mastered }))
    : []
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

function createWaveBadges(node: GraphNode): HTMLElement | null {
  const badges = buildNodeBadges(node)
  if (!badges.length) return null
  const box = document.createElement('div')
  box.className = 'kg-wave-badges'
  for (const badge of badges) {
    const chip = document.createElement('span')
    chip.className = 'kg-wave-badge'
    chip.style.setProperty('--badge-color', badge.color)
    chip.title = `${badge.label} ${badge.count}`
    chip.innerHTML = `<svg viewBox="0 0 24 24" class="kg-wave-badge-ico" aria-hidden="true"><path d="${badge.icon}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg><span class="kg-wave-badge-count">${badge.count}</span>`
    // 点角标等同于点该节点（打开详情，详情里可跳对应页面）；不吞冒泡以免影响球自身交互链路
    chip.addEventListener('click', (e) => {
      e.stopPropagation()
      emit('nodeClick', node)
    })
    box.appendChild(chip)
  }
  return box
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
  // 签名含 locked / chapterColor / 三类状态计数：技能树开关、章色或角标变化时叠加层缓存失效重建
  // （重建即触发入场动画——解锁瞬间与切换视图都有可见过渡）
  wrapper.dataset.signature = waveSignature(node)
  wrapper.dataset.base = String(symbolSize)
  // 水球动画分级（降噪）：仅进行中/薄弱（<0.7 档）的球带水波/脉冲动画，未学与已掌握静态
  if (hasMastery && mastery < 0.7) wrapper.classList.add('kg-wave-live')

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
    <circle cx="50" cy="50" r="44" fill="none" stroke="${ringColor}" stroke-opacity="0.8" stroke-width="2" ${node.locked ? 'stroke-dasharray="5 4"' : ''} />
    <circle class="kg-wave-pulse" cx="50" cy="50" r="48" fill="none" stroke="${bandColor}" stroke-opacity="0.32" stroke-width="2" />
    <text x="50" y="57" text-anchor="middle" class="kg-wave-percent">${percentText}</text>
  `
  // wrapper 是 0×0 锚点（transform 定位到节点圆心），球与文字均为锚点的绝对定位子元素——
  // 缩放时只改球的尺寸与文字的 top 偏移（updateWaveOverlayPositions），名字保持可读字号
  svg.style.left = `${-symbolSize / 2}px`
  svg.style.top = `${-symbolSize / 2}px`
  // DOM 交互层：球即视觉本体——点击/双击/悬停以球自身为准，从机制上消灭
  // canvas 命中与叠加层的坐标错位（roam 后"点 A 开 B"）；转发见 forwardRoamToChart
  svg.style.pointerEvents = 'auto'
  svg.addEventListener('click', (e) => {
    e.stopPropagation()
    emit('nodeClick', node)
  })
  svg.addEventListener('dblclick', (e) => {
    e.stopPropagation()
    emit('nodeDblClick', node)
  })
  svg.addEventListener('mouseenter', () => {
    hoveredNodeId = node.id
    applyEdgeFocus()
    setWaveNameDisplay(node.id)
  })
  svg.addEventListener('mouseleave', () => {
    if (hoveredNodeId === node.id) hoveredNodeId = null
    applyEdgeFocus()
    setWaveNameDisplay(node.id)
  })
  wrapper.appendChild(svg)

  // 学习状态角标：挂在球右上外沿，随缩放缩放（见 updateWaveOverlayPositions）
  const badges = createWaveBadges(node)
  if (badges) wrapper.appendChild(badges)

  const name = document.createElement('div')
  name.className = 'kg-wave-name'
  name.textContent = node.locked ? `🔒 ${node.name}` : node.name
  name.style.top = `${symbolSize / 2 + 12}px`
  name.style.display = waveNameVisible(node.id) ? '' : 'none'
  wrapper.appendChild(name)

  // 技能树视图章归属标注（M2）：名字上方色点 = 所属顶层章（悬停看章名）
  if (node.chapterColor) {
    const dot = document.createElement('span')
    dot.className = 'kg-wave-chapter-dot'
    dot.style.background = node.chapterColor
    dot.style.top = `${symbolSize / 2 + 3}px`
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
  for (const el of layerProgressEls.values()) el.remove()
  layerProgressEls.clear()
  culledWaveNames.clear()
}

function collectGraphPositions(): { positions: Map<string, [number, number]>; zoom: number } {
  const positions = new Map<string, [number, number]>()
  let zoom = 1
  if (!chartInstance.value) return { positions, zoom }
  const seriesModel = (chartInstance.value as any).getModel?.().getSeriesByIndex(0) as any
  const data = seriesModel?.getData?.()
  if (!data) return { positions, zoom }

  // 全局缩放因子 = 两节点「布局坐标间距 / 全局像素间距」之比。注意不能用图形元素
  // 自身的 transform 量测（局部 1 单位 ≈ 半个球径，scale 含 symbolSize 语义而非视图
  // 缩放——首版误用把球放大 symbolSize/2 倍，整屏巨球重叠，2026-10-14 用户截图打回）。
  // 先收集完全部坐标，再取头两个布局可分辨的节点算比例（不能在收集循环里提前 break）。
  let refLayout: [number, number] | null = null
  let refGlobal: [number, number] | null = null
  for (let index = 0; index < data.count(); index += 1) {
    const graphic = data.getItemGraphicEl(index) as any
    const layout = data.getItemLayout(index) as [number, number] | undefined
    const point = graphic?.transformCoordToGlobal?.(0, 0) || layout
    if (!point || !Number.isFinite(point[0]) || !Number.isFinite(point[1])) continue
    positions.set(String(data.getId(index)), [point[0], point[1]])
    if (layout && Number.isFinite(layout[0]) && Number.isFinite(layout[1])) {
      if (!refLayout || !refGlobal) {
        refLayout = [layout[0], layout[1]]
        refGlobal = [point[0], point[1]]
      } else if (Math.hypot(layout[0] - refLayout[0], layout[1] - refLayout[1]) > 1e-6) {
        const dLayout = Math.hypot(layout[0] - refLayout[0], layout[1] - refLayout[1])
        const dGlobal = Math.hypot(point[0] - refGlobal[0], point[1] - refGlobal[1])
        if (Number.isFinite(dGlobal) && dGlobal > 1e-6) zoom = dGlobal / dLayout
      }
    }
  }
  return { positions, zoom }
}

function updateWaveOverlayPositions(positions: Map<string, [number, number]>, zoom: number) {
  if (!waveOverlayRef.value) return

  const compact = zoom < ZOOM_TEXT_MIN
  waveOverlayRef.value.dataset.compact = compact ? '1' : '0'
  const zq = Math.round(zoom * 100) / 100

  const nodeMap = new Map(props.data.nodes.map(node => [node.id, node]))
  const activeIds = new Set<string>()
  interface NameCandidate { id: string; x: number; y: number; width: number; priority: number }
  const nameCandidates: NameCandidate[] = []
  for (const [nodeId, point] of positions) {
    const node = nodeMap.get(nodeId)
    // 章/知识点统一水球化（buildChartNode 已将节点设为透明），漏画任何一类都会隐身
    if (!node) continue
    activeIds.add(nodeId)

    const signature = waveSignature(node)
    let overlayNode = waveOverlayNodes.get(nodeId)
    if (!overlayNode || overlayNode.dataset.signature !== signature) {
      overlayNode?.remove()
      const symbolSize = Math.max(30, Math.min(70, 20 + (node.degree || 0) * 3))
      overlayNode = createWaveOverlayNode(node, symbolSize)
      waveOverlayNodes.set(nodeId, overlayNode)
      waveOverlayRef.value.appendChild(overlayNode)
    }
    // 动画分级随掌握度实时翻转（0.7 跨线瞬间球从静态切水波）
    overlayNode.classList.toggle('kg-wave-live', node.mastery != null && (node.mastery as number) < 0.7)
    // 锚点定位：wrapper 平移到节点圆心，球尺寸与文字 top 偏移按缩放因子更新
    overlayNode.style.transform = `translate(${point[0]}px, ${point[1]}px)`
    const baseSize = Number(overlayNode.dataset.base || 0)
    if (baseSize && overlayNode.dataset.z !== String(zq)) {
      overlayNode.dataset.z = String(zq)
      const scaled = baseSize * zq
      const svgEl = overlayNode.querySelector('svg') as SVGSVGElement | null
      if (svgEl) {
        svgEl.setAttribute('width', String(scaled))
        svgEl.setAttribute('height', String(scaled))
        svgEl.style.left = `${-scaled / 2}px`
        svgEl.style.top = `${-scaled / 2}px`
      }
      const dot = overlayNode.querySelector('.kg-wave-chapter-dot') as HTMLElement | null
      if (dot) dot.style.top = `${scaled / 2 + 3}px`
      const name = overlayNode.querySelector('.kg-wave-name') as HTMLElement | null
      if (name) name.style.top = `${scaled / 2 + 12}px`
      // 角标：锚在球顶外沿（translate(-50%,-100%) 使底边贴球顶），按缩放比缩放但设上下限保证可读
      const badges = overlayNode.querySelector('.kg-wave-badges') as HTMLElement | null
      if (badges) {
        const badgeScale = Math.min(ZOOM_BADGE_MAX, Math.max(ZOOM_BADGE_MIN, zq))
        badges.style.top = `${-(scaled / 2 + 6)}px`
        badges.style.transform = `translate(-50%, -100%) scale(${badgeScale})`
      }
    }
    // 名字碰撞剔除候选（compact 态名字全隐无需候选；hover 名字不进候选恒显示）
    if (!compact && waveNameVisible(nodeId) && nodeId !== hoveredNodeId) {
      const textLen = node.locked ? node.name.length + 2 : node.name.length
      nameCandidates.push({
        id: nodeId,
        x: point[0],
        y: point[1] + (baseSize * zq) / 2 + 14,
        width: Math.min(150, textLen * 12 + 8),
        priority: dependencyChainNodes.has(nodeId) || props.focusNodeId === nodeId ? 1 : 2,
      })
    }
  }

  cullWaveNames(nameCandidates)

  for (const [nodeId, overlayNode] of waveOverlayNodes) {
    if (!activeIds.has(nodeId)) {
      overlayNode.remove()
      waveOverlayNodes.delete(nodeId)
    }
  }
}

/** 名字碰撞剔除（贪心，2026-10-14 降噪）：DOM 名字不参与 ECharts labelLayout 的碰撞
 *  处理，大图常显名字（枢纽/薄弱/链路）互相压盖只能在这里治。同一水平带内按
 *  优先级（链路/焦点 > 其余分级常显）→ y → x 排序，区间重叠的后者隐藏。 */
function cullWaveNames(candidates: Array<{ id: string; x: number; y: number; width: number; priority: number }>) {
  culledWaveNames.clear()
  candidates.sort((a, b) => a.priority - b.priority || a.y - b.y || a.x - b.x)
  const occupied = new Map<number, Array<[number, number]>>() // 水平带 → 已占名字区间
  for (const c of candidates) {
    const band = Math.round(c.y / 34)
    const intervals = occupied.get(band) || []
    const left = c.x - c.width / 2 - 4
    const right = c.x + c.width / 2 + 4
    if (intervals.some(([il, ir]) => left < ir && il < right)) {
      culledWaveNames.add(c.id)
      continue
    }
    intervals.push([left, right])
    occupied.set(band, intervals)
  }
  for (const [nodeId, overlayNode] of waveOverlayNodes) {
    const name = overlayNode.querySelector('.kg-wave-name') as HTMLElement | null
    if (!name) continue
    if (nodeId === hoveredNodeId) {
      name.style.display = ''
      continue
    }
    name.style.display = waveNameVisible(nodeId) && !culledWaveNames.has(nodeId) ? '' : 'none'
  }
}

function createEdgeOverlayGroup(
  edge: { source: string; target: string; relationship_name: string },
  meta: { skill: boolean; lockedTarget: boolean; allEdges: boolean },
): SVGGElement {
  const relationName = edge.relationship_name.trim()
  const isDependency = DEPENDENCY_RELATIONS.has(relationName)
  const isStructural = relationName === '包含'

  // 边分级降噪（可视化第一批）："包含"=章节树骨架，灰细线几乎隐入背景；
  // 依赖/前提=语义边稍强；其余引用边次之。全局发光撤除——glow 仅在
  // hover 邻域（applyEdgeFocus）点亮，763 条 blur 光晕叠加的"发糊"由此消除。
  // 技能树语义化（2026-10-14）：指向锁定知识点的依赖边 = 灰虚线（"这条路还锁着"），
  // 可学目标 = 蓝实线；非焦点依赖边默认压到近隐（悬停/前置链路点亮），"全部依赖边"
  // 开关恢复常规强度——67 条跨章长边全部常显是技能树"看着乱"的主要来源。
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

  const group = document.createElementNS('http://www.w3.org/2000/svg', 'g')
  group.classList.add('kg-edge-group')
  group.dataset.source = edge.source
  group.dataset.target = edge.target
  group.dataset.relation = relationName
  group.dataset.baseWidth = String(baseWidth)
  group.dataset.baseOpacity = String(baseOpacity)
  group.dataset.skill = meta.skill ? '1' : '0'
  // 样式签名：锁定态 / 全显开关变化时重建（虚线与基础透明度烘焙在元素上）
  group.dataset.key = `${meta.allEdges ? 1 : 0}:${meta.lockedTarget ? 1 : 0}`

  const glow = document.createElementNS('http://www.w3.org/2000/svg', 'path')
  glow.classList.add('kg-edge-glow')
  glow.setAttribute('stroke', color)
  glow.setAttribute('stroke-width', '9')
  glow.setAttribute('stroke-linecap', 'round')
  glow.setAttribute('opacity', '0')

  const line = document.createElementNS('http://www.w3.org/2000/svg', 'path')
  line.classList.add('kg-edge-core')
  line.setAttribute('stroke', color)
  line.setAttribute('stroke-width', String(baseWidth))
  line.setAttribute('stroke-linecap', 'round')
  line.setAttribute('stroke-linejoin', 'round')
  if (dashed) line.setAttribute('stroke-dasharray', dashed)
  line.setAttribute('opacity', String(baseOpacity))

  const arrow = document.createElementNS('http://www.w3.org/2000/svg', 'polygon')
  arrow.classList.add('kg-edge-arrow')
  arrow.setAttribute('fill', color)
  arrow.setAttribute('opacity', '0.6')
  if (isStructural) arrow.setAttribute('display', 'none')

  group.append(glow, line, arrow)
  return group
}

/** hover 聚焦 + 前置链路：hover 邻接边最强（glow+加粗提亮），焦点节点的
 *  前置链路边次强（回答"要先经过什么"），hover 时其余边压暗到基础态四成。
 *  线宽统一乘当前缩放因子（限制区间防过细/过粗），与随 zoom 缩放的球保持比例。 */
function applyEdgeFocus() {
  const zoomK = Math.max(0.75, Math.min(1.5, overlayCurrentZoom))
  for (const group of edgeOverlayGroups.values()) {
    const glow = group.children[0] as SVGPathElement
    const line = group.children[1] as SVGPathElement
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
      line.setAttribute('stroke-width', String((baseWidth * 1.5 + 0.6) * zoomK))
      line.setAttribute('opacity', String(Math.min(0.95, baseOpacity * 3 + 0.25)))
      if (arrow.getAttribute('display') !== 'none') arrow.setAttribute('opacity', '1')
    } else if (inChain && !dimmed) {
      glow.setAttribute('opacity', '0.2')
      line.setAttribute('stroke-width', String((baseWidth * 1.2 + 0.3) * zoomK))
      line.setAttribute('opacity', String(Math.min(0.8, baseOpacity * 2.5 + 0.2)))
      if (arrow.getAttribute('display') !== 'none') arrow.setAttribute('opacity', '0.9')
    } else {
      glow.setAttribute('opacity', '0')
      line.setAttribute('stroke-width', String(baseWidth * zoomK))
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

function updateEdgeOverlayPositions(positions: Map<string, [number, number]>, zoom: number) {
  if (!edgeOverlayRef.value) return

  const skillMode = props.layoutMode === 'skill'
  const allEdges = Boolean(props.skillEdgesAll)
  const currentMode = Boolean(props.showMasteryWave)
  if (edgeOverlayMode !== null && edgeOverlayMode !== currentMode) clearEdgeOverlay()
  edgeOverlayMode = currentMode

  const activeEdgeIds = new Set<string>()
  const nodeMap = new Map(props.data.nodes.map(node => [node.id, node]))
  // 箭头随缩放微缩（线宽统一在 applyEdgeFocus 里按缩放因子设置）
  const arrowSize = Math.max(5, 9 * Math.min(1.4, zoom))
  const side = arrowSize / 2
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
    // 裁切半径随缩放（DOM 球已按 zoom 缩放，裁切与视觉圆对齐）
    const sourceRadius = Math.max(4, getNodeRadius(sourceNode) * zoom)
    const targetRadius = Math.max(4, getNodeRadius(targetNode) * zoom)
    if (length <= sourceRadius + targetRadius) continue

    // 按中心连线与两个节点圆的交点裁切，避免箭头尖端落到节点内部。
    const startX = x1 + ux * sourceRadius
    const startY = y1 + uy * sourceRadius
    const endX = x2 - ux * targetRadius
    const endY = y2 - uy * targetRadius
    const lockedTarget = skillMode && nodeMap.get(edge.target)?.locked === true
    const edgeId = `${edge.source}->${edge.target}:${edge.relationship_name}`
    activeEdgeIds.add(edgeId)
    const groupKey = `${allEdges ? 1 : 0}:${lockedTarget ? 1 : 0}`
    let group = edgeOverlayGroups.get(edgeId)
    if (!group || group.dataset.skill !== (skillMode ? '1' : '0') || group.dataset.key !== groupKey) {
      group?.remove()
      group = createEdgeOverlayGroup(edge, { skill: skillMode, lockedTarget, allEdges })
      edgeOverlayGroups.set(edgeId, group)
      edgeOverlayRef.value.appendChild(group)
    }

    // 技能树走线（2026-10-14 降噪）：跨行带长边走"竖出—横穿行间—竖入"三次贝塞尔
    // （控制点在两节点行高中点），起讫垂直离开/进入节点，避免直线横穿中间行带的球；
    // 短边与其他视图保持直线。箭头按末段切线（竖直）定向。
    let d: string
    let arrowPoints: string
    if (skillMode && Math.abs(dy) > 24) {
      const ym = (y1 + y2) / 2
      d = `M ${startX} ${startY} C ${startX} ${ym}, ${endX} ${ym}, ${endX} ${endY}`
      const dir = Math.sign(endY - ym) || 1
      const bx = endX
      const by = endY - dir * arrowSize
      arrowPoints = `${endX},${endY} ${bx - side},${by} ${bx + side},${by}`
    } else {
      d = `M ${startX} ${startY} L ${endX} ${endY}`
      const bx = endX - ux * arrowSize
      const by = endY - uy * arrowSize
      arrowPoints = `${endX},${endY} ${bx - uy * side},${by + ux * side} ${bx + uy * side},${by - ux * side}`
    }

    const glow = group.children[0] as SVGPathElement
    const line = group.children[1] as SVGPathElement
    const arrow = group.children[2] as SVGPolygonElement
    glow.setAttribute('d', d)
    line.setAttribute('d', d)
    arrow.setAttribute('points', arrowPoints)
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

// 坐标指纹（0.5px 精度 + 缩放因子）：布局静止或亚像素抖动时跳过 DOM 重写，
// 连续空闲十余帧后停帧（原来是无休止的 60fps 循环，页面常驻卡顿的主因）
let overlayLastSignature = ''
let overlayIdleFrames = 0
/** 当前缩放因子（applyEdgeFocus 线宽缩放用；每次同步时刷新） */
let overlayCurrentZoom = 1

/** rendered 兜底同步（2026-10-14）：ECharts 每次重绘后同步一次叠加层，滚轮/拖拽/
 *  工具栏缩放/程序化 setOption 全部覆盖。一律并入 rAF 下一帧执行——rendered 回调
 *  处于 ECharts flush 周期内，同步读元素 transform 可能拿到未收敛的中间值（曾致
 *  叠加层整体错位一列），rAF 时点渲染已落定、坐标必然终值。 */
function onChartRendered() {
  scheduleOverlayUpdate()
}

function updateOverlayFrame() {
  waveOverlayFrame = null
  const { positions, zoom } = collectGraphPositions()
  const zoomQ = Math.round(zoom * 100) / 100
  overlayCurrentZoom = zoomQ

  let signature = ''
  for (const [nodeId, point] of positions) {
    signature += `${nodeId}:${Math.round(point[0] * 2)},${Math.round(point[1] * 2)};`
  }
  signature += `@${zoomQ}` // 缩放变化也要触发 DOM 尺寸重写（球随 zoom 缩放）
  if (signature === overlayLastSignature) {
    overlayIdleFrames += 1
    if (overlayIdleFrames < 12) scheduleOverlayUpdate()
    return
  }
  overlayLastSignature = signature
  overlayIdleFrames = 0

  if (props.showMasteryWave) updateWaveOverlayPositions(positions, zoomQ)
  else clearWaveOverlayNodes()
  updateEdgeOverlayPositions(positions, zoomQ)
  updateLayerProgress(positions, zoomQ)
  scheduleOverlayUpdate()
}

/** 行带掌握进度条（技能树模式，2026-10-14）：行带"章名 · N 点"标签下方的
 *  已掌握比例条，锚点=标签伪节点（`__skill_layer_N`）坐标，尺寸随缩放；
 *  数据来自 computeSkillTreeLayout 的 layerLabels.mastered（updateChart 时刷新）。 */
function updateLayerProgress(positions: Map<string, [number, number]>, zoom: number) {
  if (!waveOverlayRef.value) return
  const active = props.layoutMode === 'skill' && skillLayerStats.length > 0 && zoom >= ZOOM_TEXT_MIN
  const seen = new Set<string>()
  if (active) {
    skillLayerStats.forEach((stat, i) => {
      const anchor = positions.get(`__skill_layer_${i}`)
      if (!anchor) return
      const id = `bar_${i}`
      seen.add(id)
      let el = layerProgressEls.get(id)
      if (!el) {
        el = document.createElement('div')
        el.className = 'kg-layer-progress'
        waveOverlayRef.value!.appendChild(el)
        layerProgressEls.set(id, el)
      }
      const w = LAYER_BAR_WIDTH * zoom
      const frac = stat.count ? stat.mastered / stat.count : 0
      el.style.width = `${w}px`
      el.style.transform = `translate(${anchor[0] - w}px, ${anchor[1] + 12 * zoom}px)`
      el.style.setProperty('--kg-layer-frac', `${Math.round(frac * 100)}%`)
      el.dataset.done = frac >= 1 ? '1' : '0'
    })
  }
  for (const [id, el] of layerProgressEls) {
    if (!seen.has(id)) {
      el.remove()
      layerProgressEls.delete(id)
    }
  }
}

// 容器尺寸观察（2026-10-14）：窗口缩放之外，侧栏面板开合只改容器宽度、不触发
// window resize——不监听容器，画布不 resize、叠加层与画布一起被裁剪错位
let resizeObserver: ResizeObserver | null = null
let resizeRaf: number | null = null

watch(
  () => [props.data, props.showLabels, props.activeTypes, props.showMasteryWave, props.layoutMode, props.focusNodeId, props.skillEdgesAll],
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
  if (chartRef.value && typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(() => {
      if (resizeRaf !== null) cancelAnimationFrame(resizeRaf)
      resizeRaf = requestAnimationFrame(() => {
        resizeRaf = null
        chartInstance.value?.resize()
        overlayLastSignature = ''  // 尺寸变化后坐标全部失效，强制重写叠加层
        scheduleOverlayUpdate()
      })
    })
    resizeObserver.observe(chartRef.value)
  }
})

onUnmounted(() => {
  if (resizeRaf !== null) cancelAnimationFrame(resizeRaf)
  resizeObserver?.disconnect()
  resizeObserver = null
  clearOverlays()
  if (chartInstance.value) {
    chartInstance.value.dispose()
  }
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
  width: 0;
  height: 0;
  pointer-events: none;
  will-change: transform;
  /* wrapper 是 0×0 锚点（transform 被定位占用），入场动画拆两处：
     锚点只淡入，缩放放内层 svg（不碰定位） */
  animation: kg-wave-fade 0.45s ease;
}
:deep(.kg-wave-svg) {
  position: absolute;
  display: block;
  overflow: visible;
  animation: kg-wave-in 0.45s ease;
  transform-origin: center center;
}
:deep(.kg-wave-chapter-dot) {
  position: absolute;
  width: 7px;
  height: 7px;
  transform: translateX(-50%);
  border-radius: 50%;
  box-shadow: 0 0 4px rgba(15, 23, 42, 0.45);
}
/* 学习状态角标（2026-10-17）：球顶外沿一排小胶囊（图标 + 计数）。
   颜色走 --badge-color（JS 按类型注入），底色/描边同色系极淡——
   与球体的掌握度色分工：球说"学到什么程度"，角标说"还有什么待处理"。 */
:deep(.kg-wave-badges) {
  position: absolute;
  left: 0;
  top: 0;
  display: flex;
  align-items: center;
  gap: 3px;
  /* 默认居中于球顶上方（JS 每帧按缩放覆盖 top/transform） */
  transform: translate(-50%, -100%);
  transform-origin: bottom center;
  pointer-events: none;
}
:deep(.kg-wave-badge) {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  height: 17px;
  padding: 0 5px;
  border-radius: 9px;
  color: var(--badge-color, #e2e8f0);
  background: rgba(15, 23, 42, 0.85);
  background: color-mix(in srgb, var(--badge-color, #64748b) 20%, rgba(15, 23, 42, 0.85));
  border: 1px solid var(--badge-color, #64748b);
  border-color: color-mix(in srgb, var(--badge-color, #64748b) 72%, transparent);
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.5);
  font-size: 10px;
  font-weight: 700;
  line-height: 1;
  white-space: nowrap;
  pointer-events: auto;
  cursor: pointer;
  transition: transform 0.12s ease, box-shadow 0.12s ease;
}
:deep(.kg-wave-badge:hover) {
  transform: translateY(-1px);
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.62);
}
:deep(.kg-wave-badge-ico) {
  width: 11px;
  height: 11px;
  flex: none;
}
:deep(.kg-wave-badge-count) {
  font-variant-numeric: tabular-nums;
}
/* compact 态：角标只留圆形图标、去掉数字，省横向空间避免糊成噪声 */
:deep(.kg-wave-overlay[data-compact='1'] .kg-wave-badges) { gap: 2px; }
:deep(.kg-wave-overlay[data-compact='1'] .kg-wave-badge) {
  width: 17px;
  height: 17px;
  padding: 0;
  justify-content: center;
  border-radius: 50%;
}
:deep(.kg-wave-overlay[data-compact='1'] .kg-wave-badge-count) { display: none; }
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
/* 动画分级：仅进行中/薄弱（.kg-wave-live）的球带水波/脉冲，未学与已掌握静态——
   268 球 × 2 个无限动画是低配机掉帧主因之一 */
:deep(.kg-wave-node:not(.kg-wave-live) .kg-wave-motion),
:deep(.kg-wave-node:not(.kg-wave-live) .kg-wave-pulse) {
  animation: none;
}
/* compact 态（zoom < 0.5）：文字整体退场（缩到可读下限以下硬显只会糊成噪声），
   信息靠 hover tooltip 与放大后恢复 */
:deep(.kg-wave-overlay[data-compact='1'] .kg-wave-name),
:deep(.kg-wave-overlay[data-compact='1'] .kg-wave-percent),
:deep(.kg-wave-overlay[data-compact='1'] .kg-wave-chapter-dot) {
  display: none !important;
}
:deep(.kg-wave-overlay[data-compact='1'] .kg-wave-motion),
:deep(.kg-wave-overlay[data-compact='1'] .kg-wave-pulse) {
  animation: none;
}
/* 行带掌握进度条（技能树模式）：章名标签下方的"已掌握 X/N"比例条 */
:deep(.kg-layer-progress) {
  position: absolute;
  left: 0;
  top: 0;
  height: 4px;
  border-radius: 2px;
  background: rgba(148, 163, 184, 0.28);
  overflow: hidden;
}
:deep(.kg-layer-progress)::after {
  content: '';
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: var(--kg-layer-frac, 0%);
  border-radius: 2px;
  background: #10b981;
  transition: width 0.4s ease;
}
:deep(.kg-layer-progress[data-done='1'])::after {
  background: #34d399;
}
@media (prefers-reduced-motion: reduce) {
  :deep(.kg-layer-progress)::after { transition: none; }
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
  position: absolute;
  /* 定宽 + translateX(-50%) 居中：锚点容器是 0×0，绝对定位子元素按可用宽度收缩
     （可用宽=0），不定宽会逐字换行竖排 */
  width: 150px;
  /* 球下方名字直接浮在画布上，跟主题字色走（球内白字有深色衬底不受影响）；
     定位 = 锚点下方（top 由 JS 按"球半径×zoom + 间距"设置），不随 zoom 缩字保持可读 */
  color: var(--text-primary);
  font-size: 12px;
  font-weight: 700;
  line-height: 15px;
  text-align: center;
  white-space: normal;
  transform: translateX(-50%);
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
