<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { GeneratedStep } from '../lesson/layout'
import StepCard from './StepCard.vue'
import {
  MAX_STEPS_PER_PAGE,
  STEP_CARD_GAP,
  pageIndexForStep,
  paginateSteps,
  type StepPage,
} from './stepsPagination'

const props = defineProps<{
  steps: GeneratedStep[]
  active?: boolean
  fullscreen?: boolean
  plain?: boolean
  ariaLabel?: string
}>()

const current = ref(0)
const pageIndex = ref(0)
const pages = ref<StepPage[]>([{ start: 0, end: Math.min(MAX_STEPS_PER_PAGE, props.steps.length) }])
const root = ref<HTMLElement | null>(null)
const measureBox = ref<HTMLElement | null>(null)
const lastKey = ref('')
let observer: ResizeObserver | undefined
let frame = 0

function clampCurrent(index: number) {
  return Math.max(0, Math.min(props.steps.length - 1, index))
}
const totalPages = computed(() => Math.max(1, pages.value.length))
const currentPage = computed(() => pages.value[pageIndex.value] ?? { start: 0, end: Math.min(MAX_STEPS_PER_PAGE, props.steps.length) })
const pageSteps = computed(() => {
  const page = currentPage.value
  return props.steps.slice(page.start, page.end).map((step, offset) => ({ step, index: page.start + offset }))
})
const atFirstStep = computed(() => current.value <= 0)
const atLastStep = computed(() => current.value >= props.steps.length - 1)
const atFirstPage = computed(() => pageIndex.value <= 0)
const atLastPage = computed(() => pageIndex.value >= totalPages.value - 1)

function budget() {
  if (typeof window === 'undefined') return 360
  if (props.fullscreen) return Math.max(240, Math.min(620, window.innerHeight - 150))
  const log = root.value?.closest('.runtime-chat-log') as HTMLElement | null
  const host = log && log.clientHeight > 0 ? log.clientHeight : window.innerHeight * 0.6
  return Math.max(210, Math.min(520, host - 120))
}

function syncPageForCurrent() {
  pageIndex.value = pageIndexForStep(pages.value, current.value)
}

function recalc(force = false) {
  if (props.active === false) return
  const width = root.value?.clientWidth || 0
  const space = budget()
  const key = `${width}:${space}:${props.steps.length}:${props.fullscreen ? 1 : 0}:${props.plain ? 1 : 0}`
  if (!force && key === lastKey.value) return
  lastKey.value = key
  void nextTick(() => {
    const box = measureBox.value
    if (!box || !width) return
    const heights = Array.from(box.querySelectorAll<HTMLElement>('.gv-step-measure-item'))
      .map(element => element.getBoundingClientRect().height)
    if (!heights.length || heights.some(height => height <= 0)) return
    const nextPages = paginateSteps(heights, space, STEP_CARD_GAP)
    if (!nextPages.length) return
    pages.value = nextPages
    pageIndex.value = pageIndexForStep(nextPages, current.value)
  })
}

function stepTo(index: number) {
  current.value = clampCurrent(index)
  syncPageForCurrent()
}
function previousStep() { stepTo(current.value - 1) }
function nextStep() { stepTo(current.value + 1) }
function reset() { stepTo(0) }
function previousPage() {
  if (pageIndex.value <= 0) return
  pageIndex.value -= 1
  if (!props.plain) current.value = pages.value[pageIndex.value].start
}
function nextPage() {
  if (pageIndex.value >= totalPages.value - 1) return
  pageIndex.value += 1
  if (!props.plain) current.value = pages.value[pageIndex.value].start
}

function scheduleRecalc() {
  if (typeof window === 'undefined') return
  if (frame) window.cancelAnimationFrame(frame)
  frame = window.requestAnimationFrame(() => {
    frame = 0
    recalc(false)
  })
}

watch(() => props.steps, () => {
  current.value = 0
  pageIndex.value = 0
  lastKey.value = ''
  void nextTick(() => recalc(true))
})
watch(() => props.active, active => {
  if (active !== false) { lastKey.value = ''; void nextTick(() => recalc(true)) }
})
watch(() => props.fullscreen, () => { lastKey.value = ''; void nextTick(() => recalc(true)) })

onMounted(() => {
  window.addEventListener('resize', scheduleRecalc)
  if (typeof ResizeObserver !== 'undefined' && root.value) {
    observer = new ResizeObserver(scheduleRecalc)
    observer.observe(root.value)
    const log = root.value.closest('.runtime-chat-log')
    if (log) observer.observe(log)
  }
  void nextTick(() => recalc(true))
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', scheduleRecalc)
  observer?.disconnect()
  if (frame && typeof window !== 'undefined') window.cancelAnimationFrame(frame)
})
</script>

<template>
  <section ref="root" class="gv-steps" :class="{ 'is-plain': props.plain }" :aria-label="props.ariaLabel || '互动步骤'">
    <div v-if="!props.plain" class="gv-step-controls">
      <span class="gv-step-progress">
        第 {{ current + 1 }} / {{ props.steps.length }} 步
        <template v-if="totalPages > 1"> · 第 {{ pageIndex + 1 }} / {{ totalPages }} 页</template>
      </span>
      <div class="gv-step-buttons">
        <button type="button" :disabled="atFirstStep" @click="previousStep">上一步</button>
        <button type="button" :disabled="atLastStep" @click="nextStep">下一步</button>
        <button type="button" :disabled="atFirstStep && atFirstPage" @click="reset">重置</button>
      </div>
    </div>
    <div class="gv-step-page">
      <StepCard
        v-for="entry in pageSteps"
        :key="entry.index"
        :step="entry.step"
        :index="entry.index"
        :current="!props.plain && entry.index === current"
        :done="!props.plain && entry.index < current"
        :plain="props.plain"
      />
    </div>
    <div v-if="totalPages > 1" class="gv-step-pager">
      <button type="button" :disabled="atFirstPage" @click="previousPage">上一页</button>
      <span>第 {{ pageIndex + 1 }} / {{ totalPages }} 页</span>
      <button type="button" :disabled="atLastPage" @click="nextPage">下一页</button>
    </div>
    <div ref="measureBox" class="gv-step-measure" aria-hidden="true">
      <div v-for="(step, index) in props.steps" :key="'measure-' + index" class="gv-step-measure-item">
        <StepCard :step="step" :index="index" :plain="props.plain" />
      </div>
    </div>
  </section>
</template>

<style scoped>
.gv-steps { position: relative; width: 100%; max-width: 100%; min-width: 0; overflow: hidden; }
.gv-step-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 10px;
  margin-bottom: 8px;
  font-size: 12px;
  color: var(--text-secondary);
}
.gv-step-progress { font-variant-numeric: tabular-nums; }
.gv-step-buttons, .gv-step-pager { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.gv-step-buttons button, .gv-step-pager button {
  min-height: 30px;
  padding: 3px 9px;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm, 8px);
  background: var(--bg-secondary);
  color: var(--color-primary);
  font: 600 12px/1.4 var(--font-sans);
  cursor: pointer;
}
.gv-step-buttons button:hover:not(:disabled), .gv-step-pager button:hover:not(:disabled) {
  background: var(--accent-soft);
  border-color: var(--accent-border);
}
.gv-step-buttons button:disabled, .gv-step-pager button:disabled { opacity: .45; cursor: default; }
.gv-step-page { display: flex; flex-direction: column; gap: 8px; min-width: 0; max-width: 100%; }
.gv-step-pager { justify-content: flex-end; margin-top: 8px; font-size: 12px; color: var(--text-secondary); }
.gv-step-measure {
  position: absolute;
  inset-inline: 0;
  top: 0;
  visibility: hidden;
  pointer-events: none;
  z-index: -1;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-width: 100%;
}
.gv-step-measure-item { min-width: 0; max-width: 100%; }
</style>
