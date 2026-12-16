<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import StepPlayer from '../../learning-runs/StepPlayer.vue'
import LessonModeBar from './LessonModeBar.vue'
import { useLessonMode } from './mode'
import type { Steps } from './layout'
import { sequentialListTrace } from './sequentialList'

const props = defineProps<{ scene: Steps; canAct?: boolean }>()
const emit = defineEmits<{
  apply: [changes: Record<string, unknown>, frameId: string]
  frame: [frameId: string]
}>()
const host = ref<HTMLElement>()
const player = ref<InstanceType<typeof StepPlayer>>()
const params = computed(() => (props.scene.parameters ?? {}) as Record<string, unknown>)
const values = computed<number[]>(() => {
  const raw = Array.isArray(params.value.values) ? params.value.values : props.scene.values
  return Array.isArray(raw) ? raw.map(Number).filter(Number.isInteger) : []
})
const initialOps = computed<string[]>(() =>
  Array.isArray(params.value.list_operations) ? params.value.list_operations.map(String) : [])
const ops = ref<string[]>([])
watch(initialOps, value => { ops.value = [...value] }, { immediate: true })
const local = computed(() => {
  try {
    return { frames: sequentialListTrace(values.value, ops.value), error: '' }
  } catch (error) {
    return {
      frames: sequentialListTrace(values.value, []),
      error: error instanceof Error ? error.message : '操作格式不正确',
    }
  }
})
const frames = computed(() => local.value.frames)
const step = ref(0)
const frame = computed(() => frames.value[Math.min(step.value, frames.value.length - 1)]!)
watch(frames, () => { step.value = Math.min(step.value, frames.value.length - 1) })
watch(step, () => emit('frame', frame.value.id))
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
defineExpose({ seek, preview, frameId: () => frame.value.id })
const previewLabel = computed(() => {
  const index = previewIndex.value
  if (index === null || index < 0 || index >= frames.value.length) return ''
  return `第 ${index + 1} 步`
})

const kind = ref<'insert' | 'delete' | 'append' | 'get'>('insert')
const position = ref(1)
const value = ref(0)
const editable = computed(() => values.value.length > 0)
const changed = computed(() =>
  ops.value.length !== initialOps.value.length
  || ops.value.some((item, index) => item !== initialOps.value[index]))
const needPosition = computed(() => kind.value !== 'append')
const needValue = computed(() => kind.value === 'insert' || kind.value === 'append')

function addOp() {
  if (!editable.value) return
  if (kind.value === 'insert') ops.value.push(`insert:${position.value}:${value.value}`)
  else if (kind.value === 'delete') ops.value.push(`delete:${position.value}`)
  else if (kind.value === 'append') ops.value.push(`append:${value.value}`)
  else ops.value.push(`get:${position.value}`)
  step.value = frames.value.length - 1
}
function removeOp(index: number) {
  ops.value.splice(index, 1)
}
function resetOps() {
  ops.value = [...initialOps.value]
}
function applyChanges() {
  if (!props.canAct || !changed.value) return
  emit('apply', { list_operations: [...ops.value] }, frame.value.id)
}
</script>

<template>
  <figure ref="host" class="seq-list" aria-label="顺序表演算">
    <figcaption>
      <b>顺序表 · 连续存储</b>
      <span>每个元素占 4 字节（示意地址）{{ changed ? ' · 本地预览（未提交）' : '' }}</span>
    </figcaption>
    <div class="cells">
      <span v-for="(item, position) in frame.array" :key="position" class="cell"
        :class="{ moving: frame.moved.includes(position) }">
        <small>{{ frame.addresses[position] }}</small>{{ item }}
      </span>
      <span v-if="!frame.array.length" class="empty">空表</span>
    </div>
    <div class="explain" aria-live="polite">{{ frame.text }}</div>
    <p v-if="local.error" class="error" role="alert">{{ local.error }}</p>
    <StepPlayer ref="player" v-model="step" :count="frames.length" @manual="manual" />
    <LessonModeBar :follow="follow" :preview-label="previewLabel" @toggle="toggle" @resume="resume" />
    <form v-if="editable" class="editor" @submit.prevent="addOp">
      <label>操作
        <select v-model="kind" aria-label="顺序表操作类型">
          <option value="insert">插入</option>
          <option value="delete">删除</option>
          <option value="append">表尾追加</option>
          <option value="get">按位置访问</option>
        </select>
      </label>
      <label v-if="needPosition">位置
        <input v-model.number="position" type="number" min="1" :max="frame.array.length + (kind === 'insert' ? 1 : 0)" aria-label="位置（从 1 起）">
      </label>
      <label v-if="needValue">数值
        <input v-model.number="value" type="number" aria-label="插入或追加的数值">
      </label>
      <button type="submit">添加操作</button>
      <button v-if="changed" type="button" @click="resetOps">撤销本地改动</button>
    </form>
    <ol v-if="ops.length" class="ops" aria-label="当前操作序列">
      <li v-for="(op, index) in ops" :key="index">
        <code>{{ op }}</code>
        <button type="button" :aria-label="`删除第 ${index + 1} 个操作`" @click="removeOp(index)">移除</button>
      </li>
    </ol>
    <button v-if="editable" type="button" class="apply" :disabled="!canAct || !changed" @click="applyChanges">
      应用这组操作
    </button>
  </figure>
</template>

<style scoped>
.seq-list { margin: 0; display: grid; gap: 8px; color: var(--text-primary); font-size: 15px; }
figcaption { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px; }
figcaption span { font-size: 12px; color: var(--text-secondary); }
.cells { display: flex; flex-wrap: wrap; gap: 8px; }
.cell { min-width: 52px; display: grid; place-items: center; padding: 7px 9px; border: 1px solid var(--border-subtle); border-radius: 9px; background: var(--bg-secondary); font-weight: 650; }
.cell small { color: var(--text-tertiary); font-size: 10px; font-weight: 400; }
.cell.moving { border-color: var(--color-primary); background: var(--accent-soft); color: var(--color-primary); }
.empty { color: var(--text-secondary); padding: 7px 9px; }
.explain { min-height: 1.6em; line-height: 1.65; }
.error { margin: 0; color: var(--color-warn, #d08a2e); font-size: 13px; }
.editor { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: end; }
.editor label { display: grid; gap: 2px; font-size: 12px; color: var(--text-secondary); }
.editor input, .editor select { padding: 4px 6px; border: 1px solid var(--border-subtle); border-radius: 6px; background: var(--bg-content); color: var(--text-primary); font: inherit; }
.editor button, .ops button, .apply { padding: 5px 9px; border: 0; border-radius: 7px; background: var(--accent-soft); color: var(--color-primary); font: 600 12px var(--font-sans); cursor: pointer; }
.editor button:disabled, .apply:disabled { opacity: .5; cursor: not-allowed; }
.ops { margin: 0; padding-inline-start: 20px; display: grid; gap: 4px; font-size: 13px; }
.ops li { display: flex; align-items: center; gap: 8px; }
.ops code { font-family: var(--font-code); }
</style>
