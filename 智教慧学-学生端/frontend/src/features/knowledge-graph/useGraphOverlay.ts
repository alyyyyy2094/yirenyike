/**
 * 图谱 2D 的 DOM 叠加层：水球节点、状态角标、边分层/聚焦、名字碰撞剔除与技能树进度条。
 * 坐标来自 ECharts，每帧读取布局坐标并同步 DOM，避免 canvas 命中与叠加层错位。
 */
import { ref, type Ref, type ShallowRef } from 'vue'
import type { ECharts } from 'echarts'
import type { GraphData, GraphNode } from '@/api/knowledge'
import { buildNodeBadges } from '@/utils/nodeBadges'
import {
  cullNameCandidates, edgeVisualStyle, getNodeRadius, graphCoordinateSignature,
  masteryBandColor, MASTERY_BAND, waveSignature, type NameCandidate,
} from './model'

export interface GraphOverlayProps {
  data: GraphData
  showLabels: boolean
  showMasteryWave?: boolean
  layoutMode?: 'force' | 'cluster' | 'skill'
  focusNodeId?: string | null
  skillEdgesAll?: boolean
}

export interface OverlayContext {
  labelTier: Set<string>
  chainNodes: Set<string>
  chainEdges: Set<string>
  skillStats: Array<{ title: string; count: number; mastered: number }>
}

interface Options {
  props: Readonly<GraphOverlayProps>
  waveOverlayRef: Ref<HTMLElement | undefined>
  edgeOverlayRef: Ref<SVGSVGElement | undefined>
  chartInstance: ShallowRef<ECharts | undefined>
  emit: (event: 'nodeClick' | 'nodeDblClick', node: GraphNode) => void
}

const ZOOM_TEXT_MIN = 0.5
const ZOOM_BADGE_MIN = 0.7
const ZOOM_BADGE_MAX = 1.4
const LAYER_BAR_WIDTH = 120

export function useGraphOverlay(options: Options) {
  const { props, waveOverlayRef, edgeOverlayRef, chartInstance, emit } = options

  const waveOverlayNodes = new Map<string, HTMLElement>()
  const edgeOverlayGroups = new Map<string, SVGGElement>()
  const layerProgressEls = new Map<string, HTMLElement>()
  const culledWaveNames = new Set<string>()
  let waveOverlayFrame: number | null = null
  let edgeOverlayMode: boolean | null = null
  let hoveredNodeId: string | null = null
  let overlayLastSignature = ''
  let overlayIdleFrames = 0
  let overlayCurrentZoom = 1
  let context: OverlayContext = {
    labelTier: new Set(),
    chainNodes: new Set(),
    chainEdges: new Set(),
    skillStats: [],
  }

  function setContext(next: OverlayContext) {
    context = next
  }

  function resetHover() {
    hoveredNodeId = null
  }

  function waveNameVisible(nodeId: string): boolean {
    return props.showLabels || context.labelTier.has(nodeId) || hoveredNodeId === nodeId
  }

  /** hover 态直接切换单个水球名字（布局静止停帧后帧循环不会刷新 DOM）。 */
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
      chip.addEventListener('click', event => {
        event.stopPropagation()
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
    // 缩放时只改球的尺寸与文字的 top 偏移，名字保持可读字号
    svg.style.left = `${-symbolSize / 2}px`
    svg.style.top = `${-symbolSize / 2}px`
    // DOM 交互层：球即视觉本体——点击/双击/悬停以球自身为准，从机制上消灭
    // canvas 命中与叠加层的坐标错位（roam 后"点 A 开 B"）
    svg.style.pointerEvents = 'auto'
    svg.addEventListener('click', event => {
      event.stopPropagation()
      emit('nodeClick', node)
    })
    svg.addEventListener('dblclick', event => {
      event.stopPropagation()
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
    for (const element of layerProgressEls.values()) element.remove()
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
    // 自身的 transform 量测（局部 1 单位 ≈ 半个球径，scale 含 symbolSize 语义而非视图缩放）。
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
    const zoomQuantized = Math.round(zoom * 100) / 100

    const nodeMap = new Map(props.data.nodes.map(node => [node.id, node]))
    const activeIds = new Set<string>()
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
      if (baseSize && overlayNode.dataset.z !== String(zoomQuantized)) {
        overlayNode.dataset.z = String(zoomQuantized)
        const scaled = baseSize * zoomQuantized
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
          const badgeScale = Math.min(ZOOM_BADGE_MAX, Math.max(ZOOM_BADGE_MIN, zoomQuantized))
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
          y: point[1] + (baseSize * zoomQuantized) / 2 + 14,
          width: Math.min(150, textLen * 12 + 8),
          priority: context.chainNodes.has(nodeId) || props.focusNodeId === nodeId ? 1 : 2,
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

  function cullWaveNames(candidates: NameCandidate[]) {
    culledWaveNames.clear()
    for (const id of cullNameCandidates(candidates)) culledWaveNames.add(id)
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
    const style = edgeVisualStyle(edge, meta)
    const group = document.createElementNS('http://www.w3.org/2000/svg', 'g')
    group.classList.add('kg-edge-group')
    group.dataset.source = edge.source
    group.dataset.target = edge.target
    group.dataset.relation = relationName
    group.dataset.baseWidth = String(style.baseWidth)
    group.dataset.baseOpacity = String(style.baseOpacity)
    group.dataset.skill = meta.skill ? '1' : '0'
    // 样式签名：锁定态 / 全显开关变化时重建（虚线与基础透明度烘焙在元素上）
    group.dataset.key = `${meta.allEdges ? 1 : 0}:${meta.lockedTarget ? 1 : 0}`

    const glow = document.createElementNS('http://www.w3.org/2000/svg', 'path')
    glow.classList.add('kg-edge-glow')
    glow.setAttribute('stroke', style.color)
    glow.setAttribute('stroke-width', '9')
    glow.setAttribute('stroke-linecap', 'round')
    glow.setAttribute('opacity', '0')

    const line = document.createElementNS('http://www.w3.org/2000/svg', 'path')
    line.classList.add('kg-edge-core')
    line.setAttribute('stroke', style.color)
    line.setAttribute('stroke-width', String(style.baseWidth))
    line.setAttribute('stroke-linecap', 'round')
    line.setAttribute('stroke-linejoin', 'round')
    if (style.dashed) line.setAttribute('stroke-dasharray', style.dashed)
    line.setAttribute('opacity', String(style.baseOpacity))

    const arrow = document.createElementNS('http://www.w3.org/2000/svg', 'polygon')
    arrow.classList.add('kg-edge-arrow')
    arrow.setAttribute('fill', style.color)
    arrow.setAttribute('opacity', '0.6')
    if (style.isStructural) arrow.setAttribute('display', 'none')

    group.append(glow, line, arrow)
    return group
  }

  /** hover 聚焦 + 前置链路：hover 邻接边最强，前置链路边次强，其余边压暗。 */
  function applyEdgeFocus() {
    let index = 0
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
      const inChain = context.chainEdges.has(`${source}->${target}:${group.dataset.relation}`)
      // 只在链路首次出现时描线，拖动画布和悬停不重复触发。
      if (inChain && !line.hasAttribute('stroke-dasharray')) {
        if (!line.classList.contains('chain-reveal')) {
          line.setAttribute('pathLength', '1')
          line.style.setProperty('--edge-delay', `${Math.min(index, 6) * 45}ms`)
          line.classList.add('chain-reveal')
        }
        index++
      } else if (line.classList.contains('chain-reveal')) {
        line.classList.remove('chain-reveal')
        line.removeAttribute('pathLength')
      }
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
      const sourceRadius = Math.max(4, getNodeRadius(sourceNode, Boolean(props.showMasteryWave)) * zoom)
      const targetRadius = Math.max(4, getNodeRadius(targetNode, Boolean(props.showMasteryWave)) * zoom)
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

      // 技能树走线：跨行带长边走"竖出—横穿行间—竖入"三次贝塞尔；短边保持直线。
      let d: string
      let arrowPoints: string
      if (skillMode && Math.abs(dy) > 24) {
        const ym = (y1 + y2) / 2
        d = `M ${startX} ${startY} C ${startX} ${ym}, ${endX} ${ym}, ${endX} ${endY}`
        const direction = Math.sign(endY - ym) || 1
        const bx = endX
        const by = endY - direction * arrowSize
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

  /** 视图变化后强制叠加层重算一次（清指纹 + 调度）。 */
  function resyncOverlay() {
    overlayLastSignature = ''
    overlayIdleFrames = 0
    scheduleOverlayUpdate()
  }

  function updateOverlayFrame() {
    waveOverlayFrame = null
    const { positions, zoom } = collectGraphPositions()
    const zoomQuantized = Math.round(zoom * 100) / 100
    overlayCurrentZoom = zoomQuantized

    const signature = graphCoordinateSignature(positions, zoomQuantized)
    if (signature === overlayLastSignature) {
      overlayIdleFrames += 1
      if (overlayIdleFrames < 12) scheduleOverlayUpdate()
      return
    }
    overlayLastSignature = signature
    overlayIdleFrames = 0

    if (props.showMasteryWave) updateWaveOverlayPositions(positions, zoomQuantized)
    else clearWaveOverlayNodes()
    updateEdgeOverlayPositions(positions, zoomQuantized)
    updateLayerProgress(positions, zoomQuantized)
    scheduleOverlayUpdate()
  }

  /** 行带掌握进度条（技能树模式）：锚点=标签伪节点坐标，尺寸随缩放。 */
  function updateLayerProgress(positions: Map<string, [number, number]>, zoom: number) {
    if (!waveOverlayRef.value) return
    const active = props.layoutMode === 'skill' && context.skillStats.length > 0 && zoom >= ZOOM_TEXT_MIN
    const seen = new Set<string>()
    if (active) {
      context.skillStats.forEach((stat, index) => {
        const anchor = positions.get(`__skill_layer_${index}`)
        if (!anchor) return
        const id = `bar_${index}`
        seen.add(id)
        let element = layerProgressEls.get(id)
        if (!element) {
          element = document.createElement('div')
          element.className = 'kg-layer-progress'
          waveOverlayRef.value!.appendChild(element)
          layerProgressEls.set(id, element)
        }
        const width = LAYER_BAR_WIDTH * zoom
        const fraction = stat.count ? stat.mastered / stat.count : 0
        element.style.width = `${width}px`
        element.style.transform = `translate(${anchor[0] - width}px, ${anchor[1] + 12 * zoom}px)`
        element.style.setProperty('--kg-layer-frac', `${Math.round(fraction * 100)}%`)
        element.dataset.done = fraction >= 1 ? '1' : '0'
      })
    }
    for (const [id, element] of layerProgressEls) {
      if (!seen.has(id)) {
        element.remove()
        layerProgressEls.delete(id)
      }
    }
  }

  return {
    setContext, resetHover, clearOverlays, scheduleOverlayUpdate, resyncOverlay, applyEdgeFocus,
  }
}
