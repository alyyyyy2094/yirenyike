<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import StepPlayer from '../../learning-runs/StepPlayer.vue'
import LessonCheckpoint from './LessonCheckpoint.vue'
import LessonCode from './LessonCode.vue'
import LessonEdit from './LessonEdit.vue'
import LessonModeBar from './LessonModeBar.vue'
import { useLessonMode } from './mode'
import type { EditField, Traversal } from './layout'

const props = defineProps<{ scene: Traversal; canAct?: boolean }>()
const emit = defineEmits<{
  apply: [changes: Record<string, unknown>, frameId: string]
  ask: [question: string, entityIds: string[], frameId: string]
  frame: [frameId: string]
}>()
const step = ref(0)
const host = ref<HTMLElement>()
const player = ref<InstanceType<typeof StepPlayer>>()
const selected = ref('')
function applySeek(index: number) {
  player.value?.seek(index)
  host.value?.scrollIntoView({ block: 'center', behavior: 'instant' })
}
const mode = useLessonMode(applySeek)
const { follow, previewIndex, manual, resume, toggle } = mode
function seek(index: number) {
  mode.anchorSeek(index)
}
function preview(index: number | null) {
  mode.preview(index)
}
function jump(index: number) {
  applySeek(index)
}
defineExpose({ seek, preview, frameId: () => frame.value.id })
const frame = computed(() => props.scene.frames[step.value])
const previewLabel = computed(() => {
  const index = previewIndex.value
  if (index === null || index < 0 || index >= props.scene.frames.length) return ''
  return `第 ${index + 1} 次访问`
})
watch(step, () => {
  selected.value = ''
  emit('frame', frame.value.id)
})
const modes = ['bfs', 'dfs'] as const
const points = computed(() => Object.fromEntries(props.scene.nodes.map((node, i) => {
  const angle = i * 2 * Math.PI / props.scene.nodes.length - Math.PI / 2
  return [node, { x: 105 + 78 * Math.cos(angle), y: 91 + 66 * Math.sin(angle) }]
})))
const unreachable = computed(() => props.scene.nodes.filter(id => !props.scene.bfs.includes(id)))
function activeEdge(mode: 'bfs' | 'dfs', a: string, b: string) {
  const path = props.scene.frames[step.value].path
  const head = props.scene[mode][step.value]
  if (mode === 'dfs') return path.includes(a) && path.includes(b) && Math.abs(path.indexOf(a) - path.indexOf(b)) === 1
  return (a === head || b === head) && props.scene.frames[step.value].queue.includes(a === head ? b : a)
}
const checkpoint = computed(() => {
  const next = props.scene.frames[step.value + 1]
  if (!next) return null
  const answer = next.active_bfs
  const ids = [answer, ...props.scene.nodes.filter(node => node !== answer)].slice(0, 4)
  return {
    prompt: '下一步广度优先会访问哪个节点？',
    answer,
    options: ids.map(id => ({ id, label: id })),
  }
})
const fields = computed<EditField[]>(() => [
  { key: 'start', label: '起点', value: props.scene.bfs[0] || '' },
  { key: 'edges', label: '边', value: JSON.stringify(props.scene.edges), hint: '例如 [["K","L"],["K","N"]]。' },
])
function pick(node: string) {
  selected.value = selected.value === node ? '' : node
}
function askSelected() {
  if (!selected.value) return
  emit('ask', `解释这个版本中访问 ${selected.value} 的依据。`, [selected.value], frame.value.id)
}
</script>

<template>
  <figure ref="host" class="compare" aria-label="同图遍历对照">
    <figcaption>从 <b>{{ scene.bfs[0] }}</b> 出发，按邻点自然顺序访问 · 无向图</figcaption>
    <div class="pair">
      <section v-for="mode in modes" :key="mode">
        <b>{{ mode === 'bfs' ? '广度优先' : '深度优先' }}</b>
        <svg viewBox="0 0 210 182" :aria-label="'第 ' + (step + 1) + ' 次访问 ' + scene[mode][step]" role="img">
          <line v-for="([a, b], i) in scene.edges" :key="i" :x1="points[a].x" :y1="points[a].y"
            :x2="points[b].x" :y2="points[b].y" :class="{ accent: activeEdge(mode, a, b) }" />
          <g v-for="node in scene.nodes" :key="node" :transform="'translate(' + points[node].x + ',' + points[node].y + ')'"
            :class="{ seen: scene[mode].slice(0, step).includes(node), active: scene[mode][step] === node, picked: selected === node }"
            :role="canAct ? 'button' : undefined" :tabindex="canAct ? 0 : undefined"
            :aria-label="`节点 ${node}`" @click="canAct && pick(node)" @keydown.enter="canAct && pick(node)">
            <circle r="18" /><text text-anchor="middle" y="6">{{ node }}</text>
          </g>
        </svg>
        <div class="order">
          <button v-for="(id, i) in scene[mode].slice(0, step + 1)" :key="id" type="button"
            :aria-label="'回看 ' + mode + ' 访问 ' + id" :aria-pressed="i === step" @click="jump(i)">{{ id }}</button>
        </div>
        <small>{{ mode === 'bfs' ? '队首 → 队尾' : '当前递归路径' }}</small>
        <div>{{ (mode === 'bfs' ? frame.queue : frame.path).join(' · ') || '空' }}</div>
        <LessonCode v-if="scene.codes?.[mode]" :code="scene.codes[mode]!" compact
          :line="mode === 'bfs' ? frame.line_bfs : frame.line_dfs" />
      </section>
    </div>
    <p aria-live="polite">第 {{ step + 1 }} 次访问，{{ scene.bfs[step] === scene.dfs[step] ? '两者都到达 ' + scene.bfs[step] : '广度优先取出 ' + scene.bfs[step] + '，深度优先访问 ' + scene.dfs[step] }}。</p>
    <p v-if="unreachable.length">从起点不可达：{{ unreachable.join('、') }}</p>
    <div v-if="selected" class="entity">
      <b>节点 {{ selected }}</b>
      <button type="button" @click="askSelected">问这个节点</button>
      <button type="button" @click="selected = ''">取消</button>
    </div>
    <StepPlayer ref="player" v-model="step" :count="scene.frames.length" @manual="manual" />
    <LessonModeBar :follow="follow" :preview-label="previewLabel" @toggle="toggle" @resume="resume" />
    <LessonCheckpoint v-if="checkpoint" :prompt="checkpoint.prompt" :options="checkpoint.options"
      :answer="checkpoint.answer" />
    <LessonEdit :fields="fields" :disabled="!canAct" @apply="emit('apply', $event, frame.id)" />
  </figure>
</template>

<style scoped>
.compare { margin: 0; font-size: 15px; line-height: 1.6; color: var(--text-primary); }
.pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); margin: 14px 0; text-align: center; }
section { padding: 0 3px; min-width: 0; }
section + section { border-left: 1px solid var(--border-subtle); }
svg { width: 100%; max-width: 245px; display: block; margin: auto; }
circle { stroke: var(--border-strong); fill: var(--bg-secondary); transition: fill var(--motion-base); }
text { fill: currentColor; font: bold 18px var(--font-code); }
g[role=button] { cursor: pointer; }
.seen circle { fill: var(--accent-soft); stroke: var(--color-primary); }
.active circle { fill: var(--color-primary); stroke: var(--color-primary); }
.active text { fill: var(--color-on-primary); }
.picked circle { stroke-width: 3; }
line { stroke: var(--border-strong); stroke-width: 1.6; }
line.accent { stroke: var(--color-primary); stroke-width: 3; }
.order { display: flex; justify-content: center; flex-wrap: wrap; gap: 2px; margin: 6px 0; }
.order button { border: none; background: none; color: inherit; border-radius: 6px; padding: 4px 6px; cursor: pointer; }
.order button[aria-pressed=true], .order button:hover { color: var(--color-primary); background: var(--accent-soft); }
small { color: var(--text-secondary); }
p { margin: 6px 0; }
.entity { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 6px 0; padding: 6px 9px; border: 1px solid var(--border-subtle); border-radius: 8px; background: var(--bg-secondary); font-size: 13px; }
.entity button { padding: 4px 8px; border: 0; border-radius: 7px; background: var(--accent-soft); color: var(--color-primary); font: 600 12px var(--font-sans); cursor: pointer; }
@media (max-width: 520px) { .pair { grid-template-columns: 1fr; } section + section { border-left: 0; border-top: 1px solid var(--border-subtle); padding-top: 10px; } }
</style>
