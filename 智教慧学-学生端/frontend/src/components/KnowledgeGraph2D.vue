<template>
  <div class="kg-chart-shell">
    <div ref="chartRef" class="kg-chart-2d" />
    <svg ref="edgeOverlayRef" class="kg-edge-overlay" aria-hidden="true" />
    <div ref="waveOverlayRef" class="kg-wave-overlay" aria-hidden="true" />
  </div>
</template>

<script setup lang="ts">
import { allowsMotion } from '@/motion'
import { onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import * as echarts from 'echarts'
import type { GraphData, GraphEdge, GraphNode } from '@/api/knowledge'
import { computeClusterLayout } from '@/utils/kgHierarchy'
import { computeSkillTreeLayout } from '@/utils/skillTree'
import {
  buildChartNode, buildSkillLayerNodes, computeDependencyChain, computeLabelTier,
  computeSkillView, type ChartNodePayload,
} from '@/features/knowledge-graph/model'
import { useGraphOverlay } from '@/features/knowledge-graph/useGraphOverlay'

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

let currentLabelTier = new Set<string>()
let dependencyChainNodes = new Set<string>()
let dependencyChainEdges = new Set<string>()
let skillLayerStats: Array<{ title: string; count: number; mastered: number }> = []

const overlay = useGraphOverlay({
  props,
  waveOverlayRef,
  edgeOverlayRef,
  chartInstance,
  emit: emit as (event: 'nodeClick' | 'nodeDblClick', node: GraphNode) => void,
})

/** canvas 无法解析 CSS 变量，渲染时读主题令牌计算值。 */
function themeTextColor(): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue('--text-primary').trim()
  return value || '#94a3b8'
}

function initChart() {
  if (!chartRef.value) return

  /** 水球层收到的滚轮/按下原样克隆转发给 zrender 监听面（viewport root，容器子元素——
   *  dispatchEvent 只在目标及其祖先触发监听，转发到容器收不到），并阻断冒泡避免双份。 */
  function forwardRoamToChart(event: Event) {
    if (!chartInstance.value) return
    event.stopPropagation()
    event.preventDefault()
    const zr = chartInstance.value.getZr() as any
    const dom: HTMLElement | undefined = zr?.painter?.getViewportRoot?.() ?? chartInstance.value.getDom()
    if (!dom) return
    if (event instanceof WheelEvent) {
      dom.dispatchEvent(new WheelEvent('wheel', {
        bubbles: false, cancelable: true,
        clientX: event.clientX, clientY: event.clientY, screenX: event.screenX, screenY: event.screenY,
        deltaX: event.deltaX, deltaY: event.deltaY, deltaZ: event.deltaZ, deltaMode: event.deltaMode,
      }))
    } else if (event instanceof MouseEvent) {
      dom.dispatchEvent(new MouseEvent(event.type, {
        bubbles: false, cancelable: true,
        clientX: event.clientX, clientY: event.clientY, screenX: event.screenX, screenY: event.screenY,
        button: event.button, buttons: event.buttons, detail: event.detail,
        altKey: event.altKey, ctrlKey: event.ctrlKey, metaKey: event.metaKey, shiftKey: event.shiftKey,
      }))
    }
  }

  // 显式 2x 渲染：Windows 125%/150% 显示缩放下 1:1 画布会被拉伸发糊
  const dpr = Math.max(window.devicePixelRatio || 1, 2)
  chartInstance.value = echarts.init(chartRef.value, undefined, { devicePixelRatio: dpr })
  // 拖拽/滚轮缩放会改变节点像素坐标——停帧状态下据此唤醒叠加层同步
  chartInstance.value.on('graphRoam', () => {
    overlay.resyncOverlay()
  })
  // 水球层拦截了球区域的原始事件——滚轮缩放/拖拽平移原样转发给 ECharts 容器，
  // 漫游手感与直点 canvas 一致（球不挡漫游）
  if (waveOverlayRef.value) {
    waveOverlayRef.value.addEventListener('wheel', forwardRoamToChart, { passive: false })
    waveOverlayRef.value.addEventListener('mousedown', forwardRoamToChart)
  }
  // 节点的点击/双击/悬停改由水球 DOM 层承接（球即视觉本体，见 useGraphOverlay）
  // ——canvas 命中测试与 DOM 叠加层是两套坐标，roam 后存在错位窗口（点 A 开 B）。
  // 视图变化的兜底唤醒：rendered 回调里并入 rAF 下一帧同步叠加层。
  chartInstance.value.on('rendered', overlay.scheduleOverlayUpdate)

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
  const chain = computeDependencyChain(filteredNodes, filteredEdges, props.focusNodeId)
  dependencyChainNodes = chain.nodeIds
  dependencyChainEdges = chain.edgeKeys
  currentLabelTier = computeLabelTier(filteredNodes, props.focusNodeId, dependencyChainNodes)
  const useDeterministic = (props.layoutMode === 'cluster' || props.layoutMode === 'skill')
    && filteredNodes.length >= 12
  const skillLayout = useDeterministic && props.layoutMode === 'skill'
    ? computeSkillTreeLayout(props.data)
    : null
  // 行带掌握进度条数据源（updateLayerProgress 消费；离开技能树模式置空即自动清除）
  skillLayerStats = skillLayout
    ? skillLayout.layerLabels.map(label => ({ title: label.title, count: label.count, mastered: label.mastered }))
    : []
  const layoutPositions = useDeterministic
    ? (skillLayout ? skillLayout.positions
      : computeClusterLayout({ nodes: filteredNodes, edges: filteredEdges, stats: props.data.stats }))
    : null

  overlay.setContext({
    labelTier: currentLabelTier,
    chainNodes: dependencyChainNodes,
    chainEdges: dependencyChainEdges,
    skillStats: skillLayerStats,
  })

  const textColor = themeTextColor()
  const personalNotes = new Map<string, string>()
  const nodes: ChartNodePayload[] = filteredNodes.map(node => {
    const payload = buildChartNode(node, currentLabelTier, {
      showLabels: props.showLabels,
      showMasteryWave: Boolean(props.showMasteryWave),
      textColor,
    })
    const attachments = (node as any).personal_attachment_count || 0
    const wrong = (node as any).wrong_count || 0
    if (attachments || wrong) {
      payload.itemStyle = { ...(payload.itemStyle || {}), borderColor: '#f59e0b', borderWidth: 3 }
      personalNotes.set(node.name, `我的资料 ${attachments} / 错题 ${wrong}`)
    }
    const position = layoutPositions?.get(node.id)
    return position ? { ...payload, x: position.x, y: position.y } : payload
  })
  if (skillLayout) nodes.push(...buildSkillLayerNodes(skillLayout, textColor))

  const links = filteredEdges.map(edge => ({
    source: edge.source,
    target: edge.target,
    value: edge.relationship_name.trim(),
    // 边统一由下层 SVG 绘制，ECharts 仅保留 links 参与力导布局。
    symbol: ['none', 'none'],
    symbolSize: [0, 0],
    lineStyle: { opacity: 0 },
  }))

  // 技能树初始视图（2026-10-13 用户要求）：不做"全图 fit"，放大到可读比例并从左上角开始。
  const skillView = skillLayout && layoutPositions
    ? computeSkillView(
      layoutPositions,
      chartInstance.value.getWidth(),
      chartInstance.value.getHeight(),
    )
    : null

  chartInstance.value.setOption({
    animation: allowsMotion(),
    animationDuration: 350,
    animationDurationUpdate: 260,
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      formatter: (params: any) => {
        if (params.dataType === 'node') {
          const note = personalNotes.get(params.data.name)
          return note ? `${params.data.name}<br/>${note}` : params.data.name
        }
        return params.data.value || ''
      },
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
  overlay.resetHover()
  overlay.applyEdgeFocus()
  overlay.scheduleOverlayUpdate()
}

// 容器尺寸观察（2026-10-14）：窗口缩放之外，侧栏面板开合只改容器宽度、不触发
// window resize——不监听容器，画布不 resize、叠加层与画布一起被裁剪错位
let resizeObserver: ResizeObserver | null = null
let resizeRaf: number | null = null

watch(
  () => [props.data, props.showLabels, props.activeTypes, props.showMasteryWave, props.layoutMode, props.focusNodeId, props.skillEdgesAll],
  () => {
    updateChart()
    overlay.resyncOverlay()
  },
  { deep: true },
)

onMounted(() => {
  initChart()
  overlay.scheduleOverlayUpdate()
  if (chartRef.value && typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(() => {
      if (resizeRaf !== null) cancelAnimationFrame(resizeRaf)
      resizeRaf = requestAnimationFrame(() => {
        resizeRaf = null
        chartInstance.value?.resize()
        overlay.resyncOverlay()
      })
    })
    resizeObserver.observe(chartRef.value)
  }
})

onUnmounted(() => {
  if (resizeRaf !== null) cancelAnimationFrame(resizeRaf)
  resizeObserver?.disconnect()
  resizeObserver = null
  overlay.clearOverlays()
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
      overlay.resyncOverlay()
    }
  },
  zoomOut: () => {
    if (!chartInstance.value) return
    const option = chartInstance.value.getOption() as any
    if (option?.series?.[0]) {
      const currentZoom = option.series[0].zoom || 1
      chartInstance.value.setOption({ series: [{ zoom: currentZoom / 1.2 }] })
      overlay.resyncOverlay()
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
    overlay.resyncOverlay()
  },
})
</script>

<style scoped src="./KnowledgeGraph2D.scss"></style>
