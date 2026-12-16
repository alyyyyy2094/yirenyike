<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import StepPlayer from '../../learning-runs/StepPlayer.vue'
import LessonCheckpoint from './LessonCheckpoint.vue'
import LessonCode from './LessonCode.vue'
import LessonEdit from './LessonEdit.vue'
import LessonModeBar from './LessonModeBar.vue'
import { useLessonMode } from './mode'
import { previewQuickSort } from './preview'
import type { EditField, QuickSort } from './layout'

const props = defineProps<{ scene: QuickSort; canAct?: boolean }>()
const emit = defineEmits<{
  apply: [changes: Record<string, unknown>, frameId: string]
  ask: [question: string, entityIds: string[], frameId: string]
  frame: [frameId: string]
}>()
const step = ref(0)
const host = ref<HTMLElement>()
const player = ref<InstanceType<typeof StepPlayer>>()
const selected = ref<number | null>(null)
const preview = ref<QuickSort | null>(null)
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
  selected.value = null
  emit('frame', frame.value.id)
})
watch(() => props.scene.artifact_id, () => {
  preview.value = null
  previewError.value = ''
})
watch(() => scene.value.frames.length, count => {
  if (step.value >= count) step.value = 0
})
const n = computed(() => scene.value.values.length)
const offset = (slot: number) => 'translateX(' + (slot * 100) + '%)'
const sorted = computed(() => new Set(frame.value.done))
const sorting = computed(() => frame.value.sorting.map(([lo, hi]) => lo + '–' + hi))
const final = computed(() => step.value === scene.value.frames.length - 1)
const checkpoint = computed(() => {
  const next = scene.value.frames[step.value + 1]
  if (!next) return null
  const other = next.sorting.length ? next.sorting[next.sorting.length - 1] : [next.lo, next.hi]
  const answer = other[0] + '–' + other[1]
  const ranges = [[frame.value.lo, frame.value.hi], ...frame.value.sorting]
    .map(([lo, hi]) => lo + '–' + hi)
    .filter((label, i, list) => list.indexOf(label) === i)
  return {
    prompt: '下一步处理哪个区间？',
    answer,
    options: [...new Set([answer, ...ranges]).values()].slice(0, 4).map(id => ({ id, label: id })),
  }
})
const fields = computed<EditField[]>(() => [
  { key: 'values', label: '数组', value: props.scene.values.join(', '), hint: '首元素为枢轴，长度 2～12。' },
])
const selectedValue = computed(() => selected.value === null ? null : scene.value.values[selected.value])
const previewSummary = computed(() => {
  if (!preview.value) return ''
  const last = preview.value.frames[preview.value.frames.length - 1]
  return `共 ${preview.value.frames.length} 步，终态 ${last.array.join('、')}`
})
function onPreview(changes: Record<string, unknown>) {
  const result = previewQuickSort(props.scene, changes)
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
function pick(id: number) {
  selected.value = selected.value === id ? null : id
}
function askSelected() {
  if (selected.value === null) return
  emit('ask', `解释这个版本中元素 ${selectedValue.value} 的最终位置依据。`, [String(selected.value)], frame.value.id)
}
</script>

<template>
  <figure ref="host" class="quicksort" aria-label="完整快速排序">
    <figcaption><b>完整快速排序 · 递归区间</b><span>{{ final ? '全部就位' : frame.label }}　第 {{ step + 1 }} / {{ scene.frames.length }} 步</span></figcaption>
    <div class="stage" :style="{ '--count': n }">
      <div v-for="(_, i) in frame.slots" :key="'slot' + i" class="slot"
        :class="{ inRange: i >= frame.lo && i <= frame.hi, sorted: sorted.has(i), pivot: i === frame.pivot_position }"
        :style="{ transform: offset(i) }">
        <span>{{ frame.slots[i] === null ? '空' : scene.values[frame.slots[i]!] }}</span>
        <small>{{ i }}</small>
      </div>
      <div v-for="(value, id) in scene.values" :key="'piece' + id" class="piece"
        :class="{ held: !frame.slots.includes(id), picked: selected === id }"
        :style="{ transform: offset(Math.max(0, frame.slots.indexOf(id))) }"
        :role="canAct ? 'button' : undefined" :tabindex="canAct ? 0 : undefined"
        :aria-label="`元素 ${value}，原下标 ${id}`" @click="canAct && pick(id)" @keydown.enter="canAct && pick(id)">
        <span>{{ value }}</span>
      </div>
    </div>
    <div class="ranges">
      <span v-for="range in sorting" :key="range" class="chip">待处理 {{ range }}</span>
      <span v-if="frame.pivot !== undefined" class="chip pivot-chip">枢轴 {{ frame.pivot }}</span>
      <span v-if="final" class="chip done">已排序 {{ sorted.size }} / {{ n }}</span>
    </div>
    <div class="explain" aria-live="polite"><b>{{ frame.label }}</b>　{{ frame.note }}</div>
    <p v-if="previewError" class="preview-note error" role="alert">本地预演不可用：{{ previewError }}</p>
    <p v-else-if="previewing" class="preview-note" role="status">本地预演（未提交）：{{ previewSummary }}。应用后由后端复核。</p>
    <div v-if="selected !== null" class="entity">
      <b>元素 {{ selectedValue }}</b><span>原下标 {{ selected }}。</span>
      <button type="button" @click="askSelected">问这个元素</button>
      <button type="button" @click="selected = null">取消</button>
    </div>
    <StepPlayer ref="player" v-model="step" :count="scene.frames.length" @manual="manual" />
    <LessonModeBar :follow="follow" :preview-label="previewLabel" @toggle="toggle" @resume="resume" />
    <LessonCheckpoint v-if="checkpoint" :prompt="checkpoint.prompt" :options="checkpoint.options" :answer="checkpoint.answer" />
    <LessonCode v-if="scene.code" :code="scene.code" :line="frame.line" />
    <LessonEdit :fields="fields" :disabled="!canAct" @preview="onPreview" @apply="applyScene" />
  </figure>
</template>

<style scoped>
.quicksort { margin: 0; color: var(--text-primary); font-size: 15px; container-type: inline-size; }
figcaption { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px; }
figcaption span { color: var(--text-secondary); font-size: 12px; }
.stage { position: relative; margin: 12px auto 0; max-width: calc(var(--count) * 72px); height: 92px; font-variant-numeric: tabular-nums; }
.slot, .piece { position: absolute; top: 22px; left: 0; width: calc(100% / var(--count)); text-align: center; }
.slot span, .piece span { display: grid; place-items: center; margin: 0 2px; border-radius: 9px; box-sizing: border-box; height: 38px; font-weight: 650; font-size: clamp(11px, calc(40cqw / var(--count)), 17px); }
.slot span { border: 1px solid var(--border-subtle); color: var(--text-tertiary); }
.slot.inRange span { border-color: var(--color-primary); }
.slot.sorted span { background: var(--accent-soft); color: var(--text-primary); }
.slot.pivot span { outline: 2px dashed var(--color-primary); }
.slot small { display: block; margin-top: 3px; color: var(--text-tertiary); }
.piece span { background: var(--bg-content); border: 1px solid var(--border-subtle); }
.piece.held { top: 0; }
.piece.held span { background: var(--color-primary); color: var(--color-on-primary); }
.piece.picked span { outline: 3px solid var(--orange); outline-offset: 2px; }
.piece { transition: transform 320ms var(--out), top 300ms var(--out); }
.ranges { display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0; min-height: 1.4em; }
.chip { padding: 2px 7px; border-radius: 999px; background: var(--bg-secondary); color: var(--text-secondary); font-size: 12px; }
.chip.done, .chip.pivot-chip { background: var(--accent-soft); color: var(--color-primary); }
.explain { line-height: 1.65; min-height: 2.8em; }
.explain b { color: var(--color-primary); }
.preview-note { margin: 6px 0; padding: 6px 9px; border-left: 3px solid var(--color-primary); background: var(--accent-soft); font-size: 13px; }
.preview-note.error { border-left-color: var(--orange); background: var(--bg-secondary); color: var(--orange); }
.entity { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 10px; margin: 6px 0; padding: 6px 9px; border: 1px solid var(--border-subtle); border-radius: 8px; background: var(--bg-secondary); font-size: 13px; }
.entity span { color: var(--text-secondary); }
.entity button { padding: 4px 8px; border: 0; border-radius: 7px; background: var(--accent-soft); color: var(--color-primary); font: 600 12px var(--font-sans); cursor: pointer; }
@media (prefers-reduced-motion: reduce) { .piece { transition: none; } }
</style>
