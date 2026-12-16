<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import StepPlayer from '../../learning-runs/StepPlayer.vue'
import LessonCheckpoint from './LessonCheckpoint.vue'
import LessonCode from './LessonCode.vue'
import LessonEdit from './LessonEdit.vue'
import LessonModeBar from './LessonModeBar.vue'
import { useLessonMode } from './mode'
import type { EditField, Partition } from './layout'

const props = defineProps<{ scene: Partition; canAct?: boolean }>()
const emit = defineEmits<{
  apply: [changes: Record<string, unknown>, frameId: string]
  ask: [question: string, entityIds: string[], frameId: string]
  frame: [frameId: string]
}>()
const step = ref(0)
const host = ref<HTMLElement>()
const player = ref<InstanceType<typeof StepPlayer>>()
const selected = ref<number | null>(null)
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
  const target = props.scene.frames[index]
  return `第 ${index + 1} 步 · ${target.label}`
})
watch(step, () => {
  selected.value = null
  emit('frame', frame.value.id)
})
const moved = computed(() => {
  const before = props.scene.frames[step.value - 1]
  if (!before || !frame.value.label.startsWith('写回')) return null
  return frame.value.slots[before.slots.indexOf(null)]
})
const n = computed(() => props.scene.values.length)
const offset = (slot: number) => 'translateX(' + (slot * 100) + '%)'
const milestones = computed(() => props.scene.frames.flatMap((f, i) =>
  !i || f.label.startsWith('写回') || i === props.scene.frames.length - 1 ? [i] : []))
function caption(i: number) {
  const f = props.scene.frames[i]
  if (!i) return '取出 ' + props.scene.values[props.scene.pivot]
  if (i === props.scene.frames.length - 1) return '枢轴归位'
  const hole = props.scene.frames[i - 1].slots.indexOf(null)
  const id = f.slots[hole]
  return id === null ? '移动元素' : props.scene.values[id] + ' 填入 ' + hole
}
const checkpoint = computed(() => {
  const next = props.scene.frames[step.value + 1]
  if (!next || step.value >= props.scene.frames.length - 1) return null
  const changed: number[] = []
  frame.value.slots.forEach((id, index) => {
    if (id !== null && next.slots[index] !== id) changed.push(id)
  })
  next.slots.forEach((id, index) => {
    if (id !== null && frame.value.slots[index] !== id && !changed.includes(id)) changed.push(id)
  })
  const candidates = changed.filter(id => id !== props.scene.pivot)
  if (!candidates.length) return null
  const answerId = candidates[0]
  const others = props.scene.values.map((_, id) => id).filter(id =>
    id !== props.scene.pivot && !candidates.includes(id))
  const ids = [answerId, ...others].slice(0, 4)
  const counts = new Map<number, number>()
  props.scene.values.forEach(value => counts.set(value, (counts.get(value) ?? 0) + 1))
  return {
    prompt: next.label.startsWith('写回') ? '下一步会把哪个元素写回空位？' : '下一步哪个元素会移动？',
    answer: String(answerId),
    options: ids.map(id => ({
      id: String(id),
      label: (counts.get(props.scene.values[id]) ?? 0) > 1
        ? `${props.scene.values[id]}（原下标 ${id}）` : String(props.scene.values[id]),
    })),
  }
})
const fields = computed<EditField[]>(() => [
  { key: 'values', label: '数组', value: props.scene.values.join(', '), hint: '用逗号分隔，长度 2～12。' },
  { key: 'pivot_index', label: '枢轴下标', value: String(props.scene.pivot) },
  { key: 'partition_scheme', label: '划分口径', value: props.scene.scheme ?? 'pit', options: ['pit', 'swap', 'lomuto'] },
])
const selectedValue = computed(() => selected.value === null ? null : props.scene.values[selected.value])
function pick(id: number) {
  selected.value = selected.value === id ? null : id
}
function askSelected() {
  if (selected.value === null) return
  emit('ask', `解释这个版本中元素 ${selectedValue.value} 的移动依据。`, [String(selected.value)], frame.value.id)
}
</script>

<template>
  <figure ref="host" class="pit" aria-label="快排一趟划分">
    <figcaption><b>{{ scene.scheme === 'swap' ? '交换法' : scene.scheme === 'lomuto' ? 'Lomuto' : '挖坑法' }} · 一趟划分</b><span>枢轴 {{ scene.values[scene.pivot] }}　下标从 0 开始</span></figcaption>
    <div class="stage" :style="{ '--count': n }">
      <div v-for="(_, i) in frame.slots" :key="'slot' + i" class="slot" :style="{ transform: offset(i) }">
        <span :class="{ hole: frame.slots[i] === null }">{{ frame.slots[i] === null ? '空' : '' }}</span>
        <small>{{ i }}</small>
      </div>
      <div v-for="(value, id) in scene.values" :key="id" class="piece"
        :class="{ pivot: id === scene.pivot, moving: id === moved, held: !frame.slots.includes(id), picked: selected === id, selecting: selected !== null && selected !== id }"
        :style="{ transform: offset(Math.max(0, frame.slots.indexOf(id))) }"
        :role="canAct ? 'button' : undefined" :tabindex="canAct ? 0 : undefined"
        :aria-label="`元素 ${value}，原下标 ${id}`" @click="canAct && pick(id)" @keydown.enter="canAct && pick(id)">
        <span>{{ value }}</span>
      </div>
      <div v-for="(pos, label) in { L: frame.lo, R: frame.hi }" :key="label" class="pointer"
        :style="{ transform: offset(pos) }">
        {{ frame.lo === frame.hi ? label === 'L' ? 'L=R' : '' : label }}
      </div>
    </div>
    <div class="explain" aria-live="polite"><b>{{ frame.label }}</b>　{{ frame.note }}</div>
    <div v-if="selected !== null" class="entity">
      <b>元素 {{ selectedValue }}</b><span>原下标 {{ selected }}，当前在第 {{ frame.slots.indexOf(selected) }} 格。</span>
      <button type="button" @click="askSelected">问这个元素</button>
      <button type="button" @click="selected = null">取消</button>
    </div>
    <div class="jump" aria-label="定位关键步骤">
      <button v-for="(i, k) in milestones" :key="i" type="button"
        :aria-pressed="step >= i && (milestones[k + 1] == null || step < milestones[k + 1])" @click="jump(i)">{{ caption(i) }}</button>
    </div>
    <button v-if="step > 0" type="button" class="back" @click="jump(0)">回到讲解起点</button>
    <StepPlayer ref="player" v-model="step" :count="scene.frames.length" @manual="manual" />
    <LessonModeBar :follow="follow" :preview-label="previewLabel" @toggle="toggle" @resume="resume" />
    <LessonCheckpoint v-if="checkpoint" :prompt="checkpoint.prompt" :options="checkpoint.options"
      :answer="checkpoint.answer" />
    <LessonCode v-if="scene.code" :code="scene.code" :line="frame.line" />
    <LessonEdit :fields="fields" :disabled="!canAct" @apply="emit('apply', $event, frame.id)" />
  </figure>
</template>

<style scoped>
.pit { margin: 0; container-type: inline-size; color: var(--text-primary); font-size: 15px; }
figcaption { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px; }
figcaption span { font-size: 12px; color: var(--text-secondary); }
.stage { position: relative; margin: 0 auto; max-width: calc(var(--count) * 78px); height: 157px; font-variant-numeric: tabular-nums; }
.slot, .piece, .pointer { position: absolute; top: 59px; left: 0; width: calc(100% / var(--count)); text-align: center; }
.slot span, .piece span { display: grid; place-items: center; margin: 0 2px; border-radius: 9px; box-sizing: border-box; height: 40px; font-weight: 650; font-size: clamp(11px, calc(43cqw / var(--count)), 18px); }
.slot small { display: block; margin-top: 4px; color: var(--text-tertiary); }
.piece span { background: var(--bg-content); border: 1px solid var(--border-subtle); }
.piece[role=button] { cursor: pointer; }
.piece.moving span { animation: lift 380ms var(--out); }
@keyframes lift { 0%, 100% { transform: translateY(0); } 35%, 72% { transform: translateY(-36px); background: var(--accent-soft); color: var(--color-primary); } }
.piece.pivot span { background: var(--color-primary); color: var(--color-on-primary); }
.piece.picked span { outline: 3px solid var(--color-primary); outline-offset: 2px; }
.piece.selecting span { opacity: .72; }
.piece, .pointer { transition: transform 380ms var(--out), top 360ms var(--out); }
.held { top: 9px; }
.held::after { content: '暂存'; position: absolute; left: calc(100% + 6px); top: 10px; width: 36px; color: var(--color-primary); font-size: 12px; }
.slot .hole { border: 1px dashed var(--color-primary); color: var(--color-primary); background: var(--accent-soft); }
.pointer { top: 125px; color: var(--color-primary); font: bold 13px/1.5 var(--font-code); }
.explain { min-height: 3.3em; line-height: 1.65; }
.explain b { color: var(--color-primary); }
.entity { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 10px; margin: 6px 0; padding: 6px 9px; border: 1px solid var(--border-subtle); border-radius: 8px; background: var(--bg-secondary); font-size: 13px; }
.entity span { color: var(--text-secondary); }
.entity button, .back { padding: 4px 8px; border: 0; border-radius: 7px; background: var(--accent-soft); color: var(--color-primary); font: 600 12px var(--font-sans); cursor: pointer; }
.jump { display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0 12px; }
.jump button { padding: 5px 8px; font-size: 13px; color: var(--text-secondary); background: none; border: 0; border-radius: 7px; cursor: pointer; }
.jump button[aria-pressed=true], .jump button:hover { color: var(--color-primary); background: var(--accent-soft); }
@media (prefers-reduced-motion: reduce) { .piece, .pointer { transition: none; } .piece.moving span { animation: none; } }
</style>
