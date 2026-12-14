<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import type { LearningTreeDiagram } from '@/api/learningRuns'
import { getMethod, listMethods, type MethodDetail, type MethodDiagram } from '@/api/learningMethods'
import LearningTree from '@/features/learning-runs/LearningTree.vue'

const methods = ref<{ method: string; section_code: string; label: string; diagram: string; limitations: string }[]>([])
const selected = ref('')
const detail = ref<MethodDetail | null>(null)
const selectedStep = ref(0)
const playing = ref(false)
const speed = ref(1)
const stepsList = ref<HTMLOListElement>()
const lastStep = computed(() => (detail.value?.steps.length ?? 0) - 1)

function seek(index: number) {
  playing.value = false
  selectedStep.value = index
}

function togglePlay() {
  if (selectedStep.value === lastStep.value) selectedStep.value = 0
  playing.value = !playing.value
}

// 逐步播放服务返回的真实步骤，换方法、变速与卸载均清除旧计时器。
watch([playing, speed, selectedStep], (_, __, cleanup) => {
  if (!playing.value) return
  if (selectedStep.value >= lastStep.value) {
    playing.value = false
    return
  }
  const timer = window.setTimeout(() => selectedStep.value++, 1400 / speed.value)
  cleanup(() => window.clearTimeout(timer))
})
watch(selectedStep, () => {
  const list = stepsList.value
  const item = list?.querySelector<HTMLElement>('.active')
  if (!list || !item) return
  const bounds = list.getBoundingClientRect()
  const rect = item.getBoundingClientRect()
  if (rect.bottom > bounds.bottom) list.scrollTop += rect.bottom - bounds.bottom
  else if (rect.top < bounds.top) list.scrollTop += rect.top - bounds.top
}, { flush: 'post' })
const loading = ref(false)
const error = ref('')

const grouped = computed(() => {
  const groups: Record<string, typeof methods.value> = {}
  for (const method of methods.value) {
    ;(groups[method.section_code] ||= []).push(method)
  }
  return groups
})

const activeDiagram = computed<MethodDiagram | null>(() => {
  if (!detail.value) return null
  const step = detail.value.steps[selectedStep.value] as Record<string, unknown> | undefined
  const stepDiagram = step?.diagram as MethodDiagram | undefined
  return stepDiagram ?? detail.value.diagram
})

const treeDiagram = computed<LearningTreeDiagram | null>(() => {
  const diagram = activeDiagram.value
  if (!diagram || !['binary_tree', 'rotation'].includes(diagram.kind) || !diagram.root) return null
  return {
    kind: diagram.kind as 'binary_tree' | 'rotation',
    root: diagram.root,
    nodes: diagram.nodes ?? [],
    edges: diagram.edges ?? [],
  }
})

const stepHeaders = computed(() => {
  const headers: string[] = []
  for (const step of detail.value?.steps ?? []) {
    for (const key of Object.keys(step)) {
      if (key !== 'diagram' && !headers.includes(key)) headers.push(key)
    }
  }
  return headers
})

function cell(value: unknown) {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

const fieldLabels: Record<string, string> = {
  mode: '方式',
  space: '空间',
  note: '说明',
  step: '步骤',
  action: '操作',
  result: '结果',
  value: '值',
  complexity: '复杂度',
  status: '状态',
}
const diagramTypeLabels: Record<string, string> = {
  table: '对照表',
  tree: '树形图',
  timeline: '时间线',
  graph: '关系图',
}
const headerLabel = (key: string) => fieldLabels[key] ?? key
const diagramTypeLabel = (value: string) => diagramTypeLabels[value] ?? value

async function load(method: string) {
  if (!method) return
  playing.value = false
  selected.value = method
  loading.value = true
  error.value = ''
  try {
    detail.value = await getMethod(method)
    selectedStep.value = 0
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '加载方法演示失败'
    detail.value = null
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  try {
    methods.value = (await listMethods()).methods
    if (methods.value.length) await load(methods.value[0].method)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '加载方法目录失败'
  }
})
</script>

<template>
  <section class="method-gallery aly-page">
    <header class="head course-heading">
      <div>
        <h1>方法演示</h1>
        <p class="sub">选择一个方法，逐步查看算法过程与图示。</p>
      </div>
      <select v-model="selected" :disabled="loading" class="picker" aria-label="选择方法" @change="load(selected)">
        <optgroup v-for="(items, section) in grouped" :key="section" :label="section">
          <option v-for="method in items" :key="method.method" :value="method.method">
            {{ method.section_code }} · {{ method.label }}
          </option>
        </optgroup>
      </select>
    </header>

    <p v-if="error" class="error">{{ error }}</p>
    <p v-if="loading" class="muted">正在加载…</p>

    <div v-if="detail" class="workspace">
      <aside class="panel steps-panel">
        <div class="panel-head">
          <h2>{{ detail.section_code }} {{ detail.label }}</h2>
          <span class="chip">{{ diagramTypeLabel(detail.diagram_type) }}</span>
        </div>
        <p class="summary">{{ detail.summary }}</p>
        <p v-if="detail.limitations" class="limit">限制：{{ detail.limitations }}</p>
        <div class="chips">
          <span v-for="item in detail.boundary_cases" :key="item" class="chip soft">{{ item }}</span>
        </div>
        <ol ref="stepsList" class="steps">
          <li v-for="(step, index) in detail.steps" :key="index" :class="{ active: index === selectedStep }">
            <button type="button" :aria-current="index === selectedStep ? 'step' : undefined" @click="seek(index)">
              <span class="step-index">{{ index + 1 }}</span>
              <span class="step-body">
                <span v-for="key in stepHeaders" :key="key" class="kv">
                  <b>{{ headerLabel(key) }}</b><span>{{ cell((step as Record<string, unknown>)[key]) }}</span>
                </span>
              </span>
            </button>
          </li>
        </ol>
      </aside>

      <section class="panel visual-panel">
        <div class="panel-head">
          <h2>图示</h2>
          <span v-if="lastStep >= 0" class="mono">第 {{ selectedStep + 1 }} / {{ lastStep + 1 }} 步</span>
        </div>
        <div v-if="lastStep > 0" class="playback" role="group" aria-label="步骤播放">
          <button type="button" class="aly-btn-ghost" :disabled="!selectedStep || loading" @click="seek(selectedStep - 1)">上一步</button>
          <button type="button" class="aly-btn" :disabled="loading" @click="togglePlay">
            {{ playing ? '暂停' : selectedStep === lastStep ? '重播' : '播放' }}
          </button>
          <button type="button" class="aly-btn-ghost" :disabled="selectedStep === lastStep || loading" @click="seek(selectedStep + 1)">下一步</button>
          <select v-model.number="speed" aria-label="播放速度">
            <option v-for="rate in [0.5, 1, 2]" :key="rate" :value="rate">{{ rate }}×</option>
          </select>
        </div>
        <LearningTree v-if="treeDiagram" :diagram="treeDiagram" :label="`${detail.label} 树形图`" />
        <div v-else-if="activeDiagram?.kind === 'table'" class="table-wrap">
          <table>
            <thead><tr><th v-for="header in activeDiagram.headers" :key="header">{{ headerLabel(header) }}</th></tr></thead>
            <tbody>
              <tr v-for="(row, index) in activeDiagram.rows" :key="index" :class="{ active: index === selectedStep }">
                <td v-for="(value, column) in row" :key="column">{{ value }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <ul v-else-if="activeDiagram?.kind === 'timeline'" class="timeline">
          <li v-for="(event, index) in activeDiagram.events" :key="index" :class="{ active: index === selectedStep }">
            <span class="dot" />
            <b>{{ event.label }}</b>
            <span>{{ event.value }}</span>
          </li>
        </ul>
        <p v-else class="muted">该方法没有独立图示，请以步骤表为准。</p>

        <details class="raw">
          <summary>当前步骤原始数据</summary>
          <pre>{{ detail.steps[selectedStep] }}</pre>
        </details>
      </section>
    </div>
  </section>
</template>

<style scoped>
.method-gallery { max-width: calc(var(--page-width) + 2 * var(--page-gutter)); margin: 0 auto; color: var(--text-primary); }
.head { display: flex; align-items: end; justify-content: space-between; gap: 20px; margin-bottom: 18px; }
.eyebrow { margin: 0; color: var(--color-primary); font-size: 12px; letter-spacing: .12em; text-transform: uppercase; }
h1 { margin: 4px 0; font-size: var(--page-heading-size); }
.sub, .muted { color: var(--text-secondary); }
.picker { min-width: 240px; padding: 9px 12px; border: 1px solid var(--bg-divider); border-radius: 10px; background: var(--bg-primary); color: var(--text-primary); }
.workspace { display: grid; grid-template-columns: minmax(300px, 420px) minmax(0, 1fr); gap: var(--card-gap); align-items: start; }
.panel { padding: var(--panel-pad); min-width: 0; border: 1px solid var(--bg-divider); border-radius: 14px; background: var(--bg-primary); }
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
h2 { margin: 0; font-size: 17px; }
.summary { line-height: 1.65; }
.limit { color: var(--orange); font-size: 13px; line-height: 1.55; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0; }
.chip { padding: 3px 8px; border: 1px solid var(--bg-divider); border-radius: 999px; font-size: 12px; }
.chip.soft { color: var(--text-secondary); }
.steps { display: grid; gap: 6px; padding: 0; margin: 12px 0 0; list-style: none; max-height: 560px; overflow: auto; }
.steps button { display: flex; width: 100%; gap: 10px; padding: 9px; border: 1px solid transparent; border-radius: 9px; background: transparent; color: inherit; text-align: left; cursor: pointer; }
.steps button:hover, .steps li.active button { border-color: var(--color-primary); background: var(--accent-soft, rgba(220, 90, 150, .12)); }
.step-index { display: grid; place-items: center; flex: 0 0 24px; height: 24px; border-radius: 50%; background: var(--bg-secondary); font-size: 12px; font-weight: 700; }
.step-body { display: grid; gap: 3px; min-width: 0; }
.kv { display: flex; gap: 8px; font-size: 12px; line-height: 1.45; }
.kv b { flex: 0 0 auto; color: var(--text-secondary); font-weight: 600; }
.kv span { overflow-wrap: anywhere; }
.visual-panel { min-height: 320px; }
.mono { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 11px; color: var(--text-secondary); }
.table-wrap { overflow: auto; margin-top: 12px; }
table { width: 100%; border-collapse: collapse; font-size: 12px; }
th, td { padding: 7px 9px; border-bottom: 1px solid var(--bg-divider); text-align: left; vertical-align: top; }
th { color: var(--text-secondary); font-weight: 600; }
.visual-panel th:first-child, .visual-panel td:first-child { white-space: nowrap; }
tr.active td { background: var(--accent-soft, rgba(220, 90, 150, .12)); }
.timeline { display: grid; gap: 10px; padding: 0; margin: 14px 0; list-style: none; }
.timeline li { display: flex; align-items: center; gap: 9px; font-size: 13px; }
.dot { width: 9px; height: 9px; border-radius: 50%; background: var(--color-primary); }
.raw { margin-top: 16px; font-size: 12px; }
.raw pre { max-height: 220px; overflow: auto; padding: 10px; border-radius: 8px; background: var(--bg-secondary); white-space: pre-wrap; overflow-wrap: anywhere; }
.error { padding: 10px 12px; border: 1px solid var(--color-danger, #d05050); border-radius: 9px; color: var(--color-danger, #d05050); }
@media (max-width: 760px) {
  .method-gallery { padding: 14px; }
  .head { align-items: stretch; flex-direction: column; }
  .workspace { grid-template-columns: 1fr; }
  .picker { width: 100%; }
}

.playback { display: flex; flex-wrap: wrap; gap: 8px; margin-block: 20px; }
.playback select { padding: 6px; border-radius: var(--radius-sm); color: inherit; background: var(--bg-primary); }
.playback button { padding-inline: 12px; }
.steps button, .visual-panel td { transition: background-color 220ms, border-color 220ms; }
.steps .active .step-index, .timeline .active .dot { animation: confirm 300ms var(--out); }
.timeline .active { color: var(--color-primary); font-weight: 650; }
.raw[open] pre { animation: rise var(--motion-base) var(--out); }
@media (max-width: 760px) {
  .steps { max-height: 28vh; }
  .visual-panel { grid-row: 1; }
  .picker { min-width: 0; }
}
</style>
