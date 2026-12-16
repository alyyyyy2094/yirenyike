<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import StepPlayer from '../../learning-runs/StepPlayer.vue'
import LessonCheckpoint from './LessonCheckpoint.vue'
import LessonCode from './LessonCode.vue'
import LessonEdit from './LessonEdit.vue'
import LessonModeBar from './LessonModeBar.vue'
import { useLessonMode } from './mode'
import { previewPath } from './preview'
import type { EditField, PathScene } from './layout'

const props = defineProps<{ scene: PathScene; canAct?: boolean }>()
const emit = defineEmits<{
  apply: [changes: Record<string, unknown>, frameId: string]
  ask: [question: string, entityIds: string[], frameId: string]
  frame: [frameId: string]
}>()
const step = ref(0)
const host = ref<HTMLElement>()
const player = ref<InstanceType<typeof StepPlayer>>()
const selected = ref('')
const preview = ref<PathScene | null>(null)
const previewError = ref('')
const previewing = computed(() => preview.value !== null)
const scene = computed(() => preview.value ?? props.scene)
function applySeek(index: number) {
  player.value?.seek(index)
  host.value?.scrollIntoView({ block: 'center', behavior: 'instant' })
}
const mode = useLessonMode(applySeek)
const { follow, previewIndex, manual, resume, toggle } = mode
function seek(index: number) {
  mode.anchorSeek(index)
}
function hoverPreview(index: number | null) {
  mode.preview(index)
}
defineExpose({ seek, preview: hoverPreview, frameId: () => frame.value.id })
const frame = computed(() => scene.value.frames[Math.min(step.value, Math.max(0, scene.value.frames.length - 1))])
const previewLabel = computed(() => {
  const index = previewIndex.value
  if (index === null || index < 0 || index >= scene.value.frames.length) return ''
  const target = scene.value.frames[index]
  return `第 ${index + 1} 步 · ${target.label}`
})
watch(step, () => {
  selected.value = ''
  emit('frame', frame.value.id)
})
watch(() => props.scene.artifact_id, () => {
  preview.value = null
  previewError.value = ''
})
watch(() => scene.value.frames.length, count => {
  if (step.value >= count) step.value = 0
})
const points = computed(() => Object.fromEntries(scene.value.nodes.map((node, i) => {
  const angle = i * 2 * Math.PI / scene.value.nodes.length - Math.PI / 2
  return [node, { x: 110 + 80 * Math.cos(angle), y: 96 + 68 * Math.sin(angle) }]
})))
const route = computed(() => scene.value.target ? scene.value.routes[scene.value.target] ?? [] : [])
const ties = computed(() => scene.value.target ? scene.value.ties[scene.value.target] ?? [] : [])
const done = computed(() => new Set(scene.value.frames.slice(0, step.value)
  .map(item => item.selected).filter((item): item is string => !!item)))
const previewSummary = computed(() => {
  if (!preview.value) return ''
  const path = preview.value.target ? preview.value.routes[preview.value.target] ?? [] : []
  return (path.length ? path.join(' → ') : '不可达')
    + (preview.value.distance !== null ? `，距离 ${preview.value.distance}` : '')
})
const markerId = 'arrow-' + Math.random().toString(36).slice(2, 9)
function inRoute(a: string, b: string) {
  const path = route.value
  return path.some((node, i) => (node === a && path[i + 1] === b) || (node === b && path[i + 1] === a))
}
function distance(node: string) {
  const value = frame.value.distances[node]
  return value === null || value === undefined ? '∞' : value
}
const checkpoint = computed(() => {
  const next = scene.value.frames[step.value + 1]
  if (!next?.selected) return null
  const ids = [next.selected, ...scene.value.nodes.filter(node => node !== next.selected)].slice(0, 4)
  return {
    prompt: '下一步会确定哪个顶点的最短距离？',
    answer: next.selected,
    options: ids.map(id => ({ id, label: id })),
  }
})
const fields = computed<EditField[]>(() => [
  { key: 'weighted_edges', label: '带权边', value: JSON.stringify(props.scene.edges.map(edge => [edge.source, edge.target, edge.weight])), hint: '例如 [["A","B",4],["B","D",2]]。' },
  { key: 'start', label: '起点', value: props.scene.start },
  { key: 'target_vertex', label: '终点', value: props.scene.target || '' },
  { key: 'path_method', label: '最短路方法', value: 'dijkstra', options: ['dijkstra'] },
])
function onPreview(changes: Record<string, unknown>) {
  const result = previewPath(props.scene, changes)
  if (result.ok) {
    preview.value = result.scene
    previewError.value = ''
  } else {
    preview.value = null
    previewError.value = result.code === 'empty' ? '' : result.message
  }
}
function applyScene(changes: Record<string, unknown>) {
  const frameId = previewing.value ? '' : frame.value.id
  preview.value = null
  previewError.value = ''
  emit('apply', changes, frameId)
}
function pick(node: string) {
  selected.value = selected.value === node ? '' : node
}
function askSelected() {
  if (!selected.value) return
  emit('ask', `解释这个版本中顶点 ${selected.value} 的距离和路径依据。`, [selected.value], frame.value.id)
}
</script>

<template>
  <figure ref="host" class="path-lesson" aria-label="最短路径演示">
    <figcaption><b>Dijkstra · 单源最短路径</b><span>起点 {{ scene.start }}<template v-if="scene.target"> · 终点 {{ scene.target }}</template></span></figcaption>
    <div class="layout">
      <svg viewBox="0 0 220 192" role="img" aria-label="带权图">
        <defs><marker :id="markerId" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 z" fill="currentColor"/></marker></defs>
        <g v-for="(edge, i) in scene.edges" :key="i">
          <line :x1="points[edge.source].x" :y1="points[edge.source].y" :x2="points[edge.target].x" :y2="points[edge.target].y"
            :class="{ route: inRoute(edge.source, edge.target), directed: scene.directed }" :marker-end="scene.directed ? `url(#${markerId})` : undefined" />
          <text :x="(points[edge.source].x + points[edge.target].x) / 2" :y="(points[edge.source].y + points[edge.target].y) / 2 - 4" class="weight">{{ edge.weight }}</text>
        </g>
        <g v-for="node in scene.nodes" :key="node" :transform="'translate(' + points[node].x + ',' + points[node].y + ')'"
          :class="{ determined: done.has(node), selected: frame.selected === node, picked: selected === node, endpoint: node === scene.start || node === scene.target }"
          :role="canAct ? 'button' : undefined" :tabindex="canAct ? 0 : undefined" :aria-label="`节点 ${node}，当前距离 ${distance(node)}`"
          @click="canAct && pick(node)" @keydown.enter="canAct && pick(node)">
          <circle r="19" /><text text-anchor="middle" y="6">{{ node }}</text>
        </g>
      </svg>
      <div class="table-wrap">
        <table>
          <caption>当前距离与前驱</caption>
          <thead><tr><th>顶点</th><th>距离</th><th>前驱</th></tr></thead>
          <tbody>
            <tr v-for="node in scene.nodes" :key="node" :class="{ active: frame.selected === node, changed: frame.changed.some(text => text.startsWith(node)) }">
              <th scope="row">{{ node }}</th><td>{{ distance(node) }}</td><td>{{ frame.predecessors[node] || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
    <p aria-live="polite"><b>{{ frame.label }}</b>　{{ frame.changed.length ? frame.changed.join('；') : '初始化：起点距离为 0，其余为 ∞。' }}</p>
    <p v-if="scene.target" class="outcome">
      当前最短路径：{{ route.length ? route.join(' → ') : '不可达' }}<template v-if="scene.distance !== null">，距离 {{ scene.distance }}</template>。
    </p>
    <p v-if="ties.length" class="tie" role="note">并列：{{ ties.map(item => item.route.join(' → ') + '（' + item.distance + '）').join('；') }}。长度相同，不能宣称唯一。</p>
    <p v-if="previewError" class="preview-note error" role="alert">本地预演不可用：{{ previewError }}</p>
    <p v-else-if="previewing" class="preview-note" role="status">本地预演（未提交）：{{ previewSummary }}。应用后由后端复核。</p>
    <div v-if="selected" class="entity">
      <b>顶点 {{ selected }}</b>
      <button type="button" @click="askSelected">问这个顶点</button>
      <button type="button" @click="selected = ''">取消</button>
    </div>
    <StepPlayer ref="player" v-model="step" :count="scene.frames.length" @manual="manual" />
    <LessonModeBar :follow="follow" :preview-label="previewLabel" @toggle="toggle" @resume="resume" />
    <LessonCheckpoint v-if="checkpoint" :prompt="checkpoint.prompt" :options="checkpoint.options" :answer="checkpoint.answer" />
    <LessonCode v-if="scene.code" :code="scene.code" :line="frame.line" />
    <LessonEdit :fields="fields" :disabled="!canAct" @preview="onPreview" @apply="applyScene" />
  </figure>
</template>

<style scoped>
.path-lesson { margin: 0; font-size: 15px; line-height: 1.6; color: var(--text-primary); container-type: inline-size; }
figcaption { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px; }
figcaption span { color: var(--text-secondary); font-size: 12px; }
.layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 10px; align-items: center; }
svg { width: 100%; max-width: 280px; margin: auto; color: var(--border-strong); }
line { stroke: currentColor; stroke-width: 1.6; }
line.directed { marker-end: url(#arrow); }
line.route { stroke: var(--color-primary); stroke-width: 3; }
circle { fill: var(--bg-secondary); stroke: currentColor; }
text { fill: var(--text-primary); font: bold 17px var(--font-code); }
g[role=button] { cursor: pointer; }
.determined circle { fill: var(--accent-soft); }
.selected circle { fill: var(--color-primary); stroke: var(--color-primary); }
.selected text { fill: var(--color-on-primary); }
.picked circle { stroke-width: 3; stroke: var(--orange); }
.endpoint text { text-decoration: underline; }
.weight { font: 12px var(--font-code); fill: var(--color-primary); }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
caption { text-align: left; color: var(--text-secondary); padding-bottom: 4px; }
th, td { padding: 4px 7px; border-bottom: 1px solid var(--bg-divider); text-align: left; }
tbody tr.active { background: var(--accent-soft); }
tbody tr.changed td { color: var(--color-primary); font-weight: 650; }
p { margin: 6px 0; }
.outcome { color: var(--text-primary); }
.tie { padding: 6px 9px; border-left: 3px solid var(--orange); background: var(--bg-secondary); }
.preview-note { padding: 6px 9px; border-left: 3px solid var(--color-primary); background: var(--accent-soft); font-size: 13px; }
.preview-note.error { border-left-color: var(--orange); background: var(--bg-secondary); color: var(--orange); }
.entity { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 6px 0; padding: 6px 9px; border: 1px solid var(--border-subtle); border-radius: 8px; background: var(--bg-secondary); font-size: 13px; }
.entity button { padding: 4px 8px; border: 0; border-radius: 7px; background: var(--accent-soft); color: var(--color-primary); font: 600 12px var(--font-sans); cursor: pointer; }
@container (max-width: 520px) { .layout { grid-template-columns: 1fr; } }
</style>
