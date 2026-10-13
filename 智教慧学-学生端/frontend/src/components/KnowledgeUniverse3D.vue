<template>
  <div class="universe-shell">
    <div ref="canvas" class="universe-canvas" />
    <aside class="universe-panel">
      <header>{{ selectedChapter?.name || '三维知识总览' }}
        <small>载入 {{ displayGraph.nodes.length }} 节点 · {{ displayGraph.links.length }} 条关系</small>
        <small>当前显示 {{ shownRelationCount }} 条线 · {{ showAllRelations ? '全量关系' : activeId ? '所选/悬停节点关联' : '关系已收起' }}</small>
      </header>
      <div class="universe-modes"><button :class="{ active: colorMode === 'chapter' }" @click="colorMode = 'chapter'">章节分色</button><button :class="{ active: colorMode === 'mastery' }" @click="colorMode = 'mastery'">掌握度</button></div>
      <button class="relation-toggle" :class="{ active: showAllRelations }" @click="showAllRelations = !showAllRelations">{{ showAllRelations ? '收起全量关系' : '显示全量关系' }}</button>
      <template v-if="colorMode === 'chapter'">
        <button class="chapter-option" :class="{ active: selectedGroup === null }" @click="selectGroup(null)">全部章节 <small>还原视野</small></button>
        <button v-for="chapter in chapters" :key="chapter.group" class="chapter-option" :class="{ active: selectedGroup === chapter.group }" @click="selectGroup(chapter.group)">
          <i :style="{ background: chapter.color }" /><span>{{ chapter.name }}</span><small>{{ groupCounts.get(chapter.group) || 0 }}节点</small>
        </button>
      </template>
      <div v-else class="mastery-key"><span><i style="background:#94a3b8" />未学 · 虚线环</span><span><i style="background:#f4869d" />薄弱 &lt;30%</span><span><i style="background:#e8b466" />进行中 30–70%</span><span><i style="background:#45d09e" />已掌握 ≥70%</span></div>
      <section v-if="selectedGroup !== null" class="chapter-summary">
        <strong>{{ selectedChapter?.name }}</strong>
        <p>当前可见 {{ chapterSummary.total }} · 已掌握 {{ chapterSummary.mastered }}</p>
        <p>薄弱 {{ chapterSummary.weak }} · 未学 {{ chapterSummary.unlearned }}</p>
        <button v-if="chapterSummary.weak" class="relation-toggle" @click="inspectWeakPoint">查看薄弱点</button>
        <small>点击知识点，在详情中查看考点与练习</small>
      </section>
      <footer>球色表示{{ colorMode === 'chapter' ? '章节' : '掌握档位' }}<br>外环弧长表示掌握度，虚线表示未学<br>总览看章节，选中节点再看关系</footer>
    </aside>
    <div class="universe-guide">拖动旋转 · 滚轮缩放 · 单击查看 · 双击钻取</div>
    <div v-if="error" class="universe-error">{{ error }}<br>请启用浏览器硬件加速后刷新，也可通过章节选择查看内容</div>
    <div v-if="hovered" class="universe-label">{{ hovered.name }}<small>{{ hoveredChapter }} · {{ hovered.mastery == null ? '未学' : `掌握度 ${Math.round(hovered.mastery * 100)}%` }}</small></div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import ForceGraph3D, { type ForceGraph3DInstance, type NodeObject, type LinkObject } from '3d-force-graph'
import { Group, Mesh, SphereGeometry, MeshBasicMaterial, MeshPhongMaterial, Sprite, SpriteMaterial, CanvasTexture, AdditiveBlending } from 'three'
import SpriteText from 'three-spritetext'
import type { GraphData, GraphNode } from '@/api/knowledge'
import { buildKnowledgeUniverse, universeChapters, UNIVERSE_COLORS } from '@/utils/kg3DLayout'

const props = defineProps<{ data: GraphData; overviewData?: GraphData; showLabels: boolean; focusNodeId?: string | null }>()
const emit = defineEmits<{ nodeClick: [node: GraphNode]; nodeDblClick: [node: GraphNode]; viewStats: [stats: { shownRelations: number; scope: string }] }>()
type Star = NodeObject & { id: string; raw: GraphNode; group: number }
type Connection = LinkObject<Star>
const canvas = ref<HTMLElement>()
const hovered = ref<GraphNode | null>(null)
const error = ref('')
const colorMode = ref<'chapter' | 'mastery'>('chapter')
const selectedGroup = ref<number | null>(null)
const showAllRelations = ref(false)
const chapters = computed(() => universeChapters(props.overviewData || props.data))
const displayGraph = computed(() => buildKnowledgeUniverse(props.data, props.overviewData || props.data))
const selectedChapter = computed(() => chapters.value.find(c => c.group === selectedGroup.value))
const chapterPoints = computed(() => displayGraph.value.nodes.filter(n => n.group === selectedGroup.value && n.raw.type !== 'Chapter'))
const chapterSummary = computed(() => ({
  total: chapterPoints.value.length,
  mastered: chapterPoints.value.filter(n => n.raw.mastery != null && n.raw.mastery >= .7).length,
  weak: chapterPoints.value.filter(n => n.raw.mastery != null && n.raw.mastery < .3).length,
  unlearned: chapterPoints.value.filter(n => n.raw.mastery == null).length,
}))
const groupCounts = computed(() => {
  const counts = new Map<number, number>()
  for (const n of displayGraph.value.nodes) counts.set(n.group, (counts.get(n.group) || 0) + 1)
  return counts
})
const hoveredChapter = computed(() => {
  const node = displayGraph.value.nodes.find(n => n.id === hovered.value?.id)
  return chapters.value.find(c => c.group === node?.group)?.name || ''
})
let graph: ForceGraph3DInstance<Star, Connection> | null = null
let observer: ResizeObserver | null = null
const activeId = ref<string | null>(null)
const shownRelationCount = ref(0)
let pinnedId: string | null = null
let lastClick: { id: string; time: number } | null = null
let clickTimer: ReturnType<typeof setTimeout> | null = null
const geometry = new SphereGeometry(1, 24, 20)
const textures: CanvasTexture[] = []
const materials: (MeshBasicMaterial | MeshPhongMaterial | SpriteMaterial)[] = []
let glowTexture: CanvasTexture | null = null
const nodeObjects = new Map<string, Group>()
const visibleNodeById = computed(() => new Map(displayGraph.value.nodes.map(n => [n.id, n])))
const rings = new Map<string, CanvasTexture>()
function progressRing(mastery: number | null | undefined) {
  const key = mastery == null ? 'unlearned' : String(Math.round(Math.max(0, Math.min(1, mastery)) * 100))
  if (rings.has(key)) return rings.get(key)!
  const c = document.createElement('canvas'); c.width = c.height = 96
  const ctx = c.getContext('2d')!; ctx.lineWidth = 3; ctx.strokeStyle = 'rgba(173,191,220,.3)'
  if (mastery == null) ctx.setLineDash([5, 5])
  ctx.beginPath(); ctx.arc(48, 48, 38, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([])
  if (mastery != null && mastery > 0) {
    ctx.strokeStyle = '#e7f1ff'; ctx.lineWidth = 4; ctx.beginPath(); ctx.arc(48, 48, 38, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.max(0, Math.min(1, mastery))); ctx.stroke()
  }
  const texture = new CanvasTexture(c); rings.set(key, texture); textures.push(texture); return texture
}

function glow() {
  if (glowTexture) return glowTexture
  const c = document.createElement('canvas'); c.width = c.height = 64
  const ctx = c.getContext('2d')!
  const gradient = ctx.createRadialGradient(32, 32, 0, 32, 32, 32)
  gradient.addColorStop(0, 'rgba(255,255,255,.8)'); gradient.addColorStop(.2, 'rgba(255,255,255,.3)'); gradient.addColorStop(1, 'rgba(255,255,255,0)')
  ctx.fillStyle = gradient; ctx.fillRect(0, 0, 64, 64)
  glowTexture = new CanvasTexture(c); textures.push(glowTexture)
  return glowTexture
}
function nodeColor(n: Star) {
  if (colorMode.value === 'chapter') return UNIVERSE_COLORS[n.group % UNIVERSE_COLORS.length]
  return n.raw.mastery == null ? '#94a3b8' : n.raw.mastery >= .7 ? '#45d09e' : n.raw.mastery >= .3 ? '#e8b466' : '#f4869d'
}
function star(n: Star) {
  let group = nodeObjects.get(n.id)
  const chapterAnchor = chapters.value.some(c => c.id === n.id)
  const size = chapterAnchor ? 11 : n.raw.name === '数据结构' ? 7 : n.raw.type === 'Chapter' ? 3 : 1.6 + Math.min(.4, (n.raw.degree || 0) / 40)
  // 总览仅章名；聚焦章节后只展示少量核心点，避免标签铺满空间。
  const focusLabels = selectedGroup.value === null ? [] : displayGraph.value.nodes
    .filter(point => point.group === selectedGroup.value && point.raw.type !== 'Chapter')
    .sort((a, b) => (b.raw.degree || 0) - (a.raw.degree || 0)).slice(0, 6)
  const wantsLabel = chapterAnchor || n.raw.name === '数据结构' ||
    (props.showLabels && focusLabels.some(point => point.id === n.id)) || n.id === activeId.value || n.id === props.focusNodeId
  if (group) {
    let label = group.userData.label as SpriteText | undefined
    if (!label && wantsLabel) {
      label = new SpriteText(n.raw.name); label.color = '#e5eaf6'; label.textHeight = chapterAnchor ? 9 : 4.5; label.position.y = size + (chapterAnchor ? 12 : 5)
      group.add(label); group.userData.label = label
    }
    if (label) label.visible = wantsLabel
    const muted = selectedGroup.value !== null && selectedGroup.value !== n.group
    for (const child of group.children) {
      if (child instanceof Mesh && (child.material instanceof MeshBasicMaterial || child.material instanceof MeshPhongMaterial)) { child.material.color.set(nodeColor(n)); if (child.material instanceof MeshPhongMaterial) child.material.emissive.set(nodeColor(n)); child.material.opacity = muted ? .12 : 1 }
      if (child instanceof Sprite && child.material instanceof SpriteMaterial && child !== label) { child.material.opacity = muted ? .025 : child.userData.halo ? .16 : .6; if (child.userData.halo) child.material.color.set(nodeColor(n)) }
    }
    if (label) label.material.opacity = muted ? .15 : 1
    return group
  }
  group = new Group()
  nodeObjects.set(n.id, group)
  const coreMaterial = chapterAnchor ? new MeshPhongMaterial({ color: nodeColor(n), emissive: nodeColor(n), emissiveIntensity: .22, transparent: true, shininess: 28, specular: '#435064' }) : new MeshBasicMaterial({ color: nodeColor(n), transparent: true }); materials.push(coreMaterial)
  const core = new Mesh(geometry, coreMaterial); core.scale.setScalar(size); group.add(core)
  const haloMaterial = new SpriteMaterial({ map: glow(), color: nodeColor(n), transparent: true, opacity: .48, blending: AdditiveBlending, depthWrite: false }); materials.push(haloMaterial)
  const halo = new Sprite(haloMaterial); halo.userData.halo = true; halo.scale.setScalar(size * 4); group.add(halo)
  const ringMaterial = new SpriteMaterial({ map: progressRing(n.raw.mastery), transparent: true, opacity: .45, depthWrite: false }); materials.push(ringMaterial)
  const ring = new Sprite(ringMaterial); ring.scale.setScalar(size * 4.5); group.add(ring)
  if (wantsLabel) {
    const label = new SpriteText(n.raw.name); label.color = '#e5eaf6'; label.textHeight = chapterAnchor ? 9 : 4.5; label.position.y = size + (chapterAnchor ? 12 : 5)
    group.add(label)
    group.userData.label = label
  }
  return star(n)
}
const endpoint = (value: string | number | Star | undefined) => typeof value === 'object' ? value.id : String(value)
function highlight() {
  if (!graph) return
  const relationVisible = (link: Connection) => showAllRelations.value || !!activeId.value &&
    (endpoint(link.source) === activeId.value || endpoint(link.target) === activeId.value)
  shownRelationCount.value = displayGraph.value.links.filter(relationVisible).length
  emit('viewStats', { shownRelations: shownRelationCount.value, scope: selectedChapter.value?.name || '全部章节' })
  graph.linkVisibility(relationVisible)
  graph.linkColor(link => {
    if (activeId.value && (endpoint(link.source) === activeId.value || endpoint(link.target) === activeId.value)) return 'rgba(226,239,255,.85)'
    if (selectedGroup.value !== null) {
      const a = visibleNodeById.value.get(endpoint(link.source))
      const b = visibleNodeById.value.get(endpoint(link.target))
      return a?.group === selectedGroup.value && b?.group === selectedGroup.value ? 'rgba(173,201,241,.35)' : 'rgba(145,162,195,.025)'
    }
    return activeId.value ? 'rgba(145,162,195,.025)' : 'rgba(145,162,195,.07)'
  })
    .linkWidth(link => activeId.value && (endpoint(link.source) === activeId.value || endpoint(link.target) === activeId.value) ? .75 : .16)
    .nodeThreeObject(n => star(n))
}
function rebuild() {
  if (!graph) return
  if (pinnedId && !visibleNodeById.value.has(pinnedId)) pinnedId = null
  hovered.value = null
  activeId.value = pinnedId || props.focusNodeId || null
  for (const object of nodeObjects.values()) {
    const label = object.userData.label as SpriteText | undefined
    label?.material.map?.dispose(); label?.material.dispose()
  }
  nodeObjects.clear()
  for (const material of materials.splice(0)) material.dispose()
  graph.graphData(displayGraph.value)
  highlight()
}
function resize() {
  if (graph && canvas.value) graph.width(canvas.value.clientWidth).height(canvas.value.clientHeight)
}
function resetView() {
  selectedGroup.value = null; pinnedId = null; activeId.value = props.focusNodeId || null
  graph?.cameraPosition({ x: 0, y: 110, z: 880 }, { x: 0, y: 0, z: 0 }, 600)
  highlight()
}
function selectGroup(group: number | null) {
  pinnedId = null; activeId.value = null; hovered.value = null
  selectedGroup.value = selectedGroup.value === group ? null : group
  if (selectedGroup.value === null) { resetView(); highlight(); return }
  const points = displayGraph.value.nodes.filter(n => n.group === selectedGroup.value)
  if (points.length && graph) {
    const center = points.reduce((p, n) => ({ x: p.x + n.x / points.length, y: p.y + n.y / points.length, z: p.z + n.z / points.length }), { x: 0, y: 0, z: 0 })
    graph.cameraPosition({ x: center.x + 65, y: center.y + 50, z: center.z + 220 }, center, 700)
  }
  highlight()
}
function zoom(factor: number) {
  if (!graph) return
  const p = graph.cameraPosition()
  const target = (graph.controls() as unknown as { target: { x: number; y: number; z: number } }).target
  graph.cameraPosition({ x: target.x + (p.x - target.x) * factor, y: target.y + (p.y - target.y) * factor, z: target.z + (p.z - target.z) * factor }, target, 250)
}
function inspectWeakPoint() {
  const point = [...chapterPoints.value].filter(n => n.raw.mastery != null && n.raw.mastery < .3)
    .sort((a, b) => a.raw.mastery! - b.raw.mastery!)[0]
  if (!point || !graph) return
  pinnedId = point.id; activeId.value = point.id; hovered.value = point.raw
  emit('nodeClick', point.raw); highlight()
  graph.cameraPosition({ x: point.x + 35, y: point.y + 25, z: point.z + 130 }, point, 650)
}
function visibility() { if (document.hidden) graph?.pauseAnimation(); else graph?.resumeAnimation() }
onMounted(() => {
  try {
    const instance = new ForceGraph3D(canvas.value!, { controlType: 'orbit', rendererConfig: { antialias: true, alpha: true } }) as unknown as ForceGraph3DInstance<Star, Connection>
    graph = instance
    instance
      .backgroundColor('#080c16').showNavInfo(false).enableNodeDrag(false).cooldownTicks(0)
      .nodeThreeObject(star).nodeLabel(() => '').linkOpacity(.6)
      .onNodeHover(n => { hovered.value = n?.raw || null; activeId.value = n?.id || pinnedId || props.focusNodeId || null; highlight() })
      .onBackgroundClick(() => { pinnedId = null; activeId.value = props.focusNodeId || null; highlight() })
      .onNodeClick(n => {
        const now = Date.now()
        if (clickTimer) { clearTimeout(clickTimer); clickTimer = null }
        if (lastClick && lastClick.id === n.id && now - lastClick.time < 320) { emit('nodeDblClick', n.raw); lastClick = null }
        else {
          pinnedId = n.id; activeId.value = n.id; highlight()
          emit('nodeClick', n.raw); lastClick = { id: n.id, time: now }
          const target = { x: n.x || 0, y: n.y || 0, z: n.z || 0 }
          const distance = n.raw.type === 'Chapter' ? 220 : 110
          // 等待双击窗口结束再飞近，避免第一次点击移动目标导致第二次点空。
          clickTimer = setTimeout(() => {
            if (pinnedId === n.id) instance.cameraPosition({ x: target.x + 35, y: target.y + 25, z: target.z + distance }, target, 650)
            clickTimer = null
          }, 330)
        }
      })
    instance.renderer().setPixelRatio(Math.min(window.devicePixelRatio, 1.5))
    rebuild(); resize(); resetView()
    observer = new ResizeObserver(resize); observer.observe(canvas.value!)
    document.addEventListener('visibilitychange', visibility)
  } catch { error.value = '当前浏览器无法初始化三维视图' }
})
watch(() => props.data, rebuild)
watch(() => props.overviewData, rebuild)
watch(() => [props.showLabels, props.focusNodeId], () => { activeId.value = props.focusNodeId || pinnedId; highlight() })
watch(colorMode, highlight)
watch(showAllRelations, highlight)
onUnmounted(() => {
  if (clickTimer) clearTimeout(clickTimer)
  observer?.disconnect(); document.removeEventListener('visibilitychange', visibility)
  graph?._destructor(); graph = null; geometry.dispose()
  for (const object of nodeObjects.values()) {
    const label = object.userData.label as SpriteText | undefined
    label?.material.map?.dispose(); label?.material.dispose()
  }
  nodeObjects.clear()
  for (const material of materials) material.dispose()
  for (const texture of textures) texture.dispose()
})
defineExpose({ zoomIn: () => zoom(.8), zoomOut: () => zoom(1.25), resetView })
</script>

<style scoped>
.universe-shell { position: relative; width: 100%; height: 100%; min-height: 520px; overflow: hidden; background: radial-gradient(ellipse at 50% 45%, #141b2c, #080c16 70%); border-radius: 12px; }
.universe-canvas { width: 100%; height: 100%; min-height: 520px; }
.universe-guide { position: absolute; bottom: 18px; left: 50%; transform: translateX(-50%); color: #9caac4; font-size: 12px; padding: 10px 18px; border: 1px solid #263147; background: #0d1423dd; border-radius: 22px; pointer-events: none; white-space: nowrap; }
.universe-label { position: absolute; top: 18px; left: 20px; color: #edf2ff; font-size: 16px; pointer-events: none; background: #0d1423e8; border: 1px solid #263147; padding: 12px 16px; border-radius: 10px; }
.universe-label small { display: block; margin-top: 5px; color: #9caac4; font-size: 12px; }
.universe-error { position: absolute; inset: 0; display: grid; place-content: center; text-align: center; color: #c6d0e4; line-height: 2; }
.universe-panel { position: absolute; top: 18px; left: 18px; width: 205px; max-height: calc(100% - 90px); overflow: auto; color: #dce5f6; padding: 14px; background: #0b1120dc; border: 1px solid #263147; border-radius: 14px; backdrop-filter: blur(14px); }
.universe-panel header { font-size: 14px; font-weight: 600; margin-bottom: 12px; }
.universe-panel header small { display: block; font-size: 10px; color: #8d9db8; margin-top: 5px; font-weight: 400; }
.universe-modes { display: flex; gap: 4px; margin-bottom: 12px; }
.universe-panel button { color: #9baac4; background: transparent; border: 1px solid transparent; cursor: pointer; border-radius: 7px; font: inherit; }
.universe-modes button { padding: 7px 9px; font-size: 11px; }
.relation-toggle { width: 100%; padding: 7px; font-size: 11px !important; margin-bottom: 10px; border-color: #263147 !important; }
.universe-panel button.active { border-color: #42516c; color: #e5edff; background: #1b2940; }
.chapter-option { display: flex; align-items: center; gap: 8px; width: 100%; padding: 8px 6px; font-size: 11px !important; text-align: left; }
.chapter-option span { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.chapter-option small { color: #7d8da8; font-size: 10px; margin-left: auto; }
.universe-panel i { display: inline-block; width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; }
.universe-panel footer { border-top: 1px solid #263147; margin-top: 12px; padding-top: 10px; color: #8d9db8; font-size: 10px; line-height: 1.8; }
.mastery-key { display: grid; gap: 14px; padding: 6px 3px; font-size: 11px; }
.mastery-key i { margin-right: 7px; }
.chapter-summary { border-top: 1px solid #263147; margin-top: 12px; padding-top: 12px; }
.chapter-summary strong { font-size: 12px; }
.chapter-summary p { color: #a9b6ca; font-size: 11px; line-height: 1.7; margin: 7px 0; }
.chapter-summary small { font-size: 10px; color: #8899b3; line-height: 1.7; }
.universe-label { left: 258px; }
@media (min-width: 900px) { .universe-canvas { margin-left: 250px; width: calc(100% - 250px); } }
@media (max-width: 700px) { .universe-panel { width: 160px; padding: 10px; } .universe-label { left: auto; right: 12px; top: 12px; max-width: 180px; font-size: 12px; } .universe-guide { font-size: 10px; } }
</style>
