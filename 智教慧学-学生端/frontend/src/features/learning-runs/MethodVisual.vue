<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { LearningTreeDiagram } from '@/api/learningRuns'
import type { MethodDetail, MethodDiagram } from '@/api/learningMethods'
import StepPlayer from './StepPlayer.vue'
import LearningTree from './LearningTree.vue'

const props = defineProps<{ detail: MethodDetail; compact?: boolean; initialStep?: number }>()
const selectedStep = ref(props.initialStep ?? 0)

watch(() => props.detail.method, () => { selectedStep.value = props.initialStep ?? 0 })

const activeDiagram = computed<MethodDiagram | null>(() => {
  const step = props.detail.steps[selectedStep.value] as Record<string, unknown> | undefined
  const stepDiagram = step?.diagram as MethodDiagram | undefined
  return stepDiagram ?? props.detail.diagram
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
  for (const step of props.detail.steps ?? []) {
    for (const key of Object.keys(step)) {
      if (key !== 'diagram' && !headers.includes(key)) headers.push(key)
    }
  }
  return headers
})

const labels: Record<string, string> = {
  step: '步骤', action: '操作', result: '结果', value: '值', note: '说明', status: '状态',
  mode: '方式', complexity: '复杂度', space: '空间', time: '时间', queue: '队列', stack: '栈',
}
function cell(value: unknown): string {
  if (Array.isArray(value)) return value.map(cell).join('、') || '空'
  if (value === null || value === undefined) return '—'
  if (typeof value === 'object') return Object.entries(value)
    .map(([key, item]) => (labels[key] ?? key) + '：' + cell(item)).join('，') || '—'
  return String(value)
}
</script>

<template>
  <section class="method-visual" :class="{ compact }" aria-label="方法演示">
    <header class="method-head">
      <div>
        <p class="method-eyebrow">{{ detail.section_code }} · {{ detail.label }}</p>
        <p v-if="!compact" class="method-summary">{{ detail.summary }}</p>
      </div>
      <span v-if="!compact" class="method-chip">{{ detail.diagram_type }}</span>
    </header>
    <p v-if="!compact && detail.limitations" class="method-limit">限制：{{ detail.limitations }}</p>
    <div v-if="!compact && detail.boundary_cases.length" class="method-chips">
      <span v-for="item in detail.boundary_cases" :key="item" class="method-chip soft">{{ item }}</span>
    </div>

    <div class="method-body">
      <ol class="method-steps">
        <li v-for="(step, index) in detail.steps" v-show="!compact || index === selectedStep"
          :key="index" :class="{ active: index === selectedStep }">
          <component :is="compact ? 'div' : 'button'" class="step-row"
            :type="compact ? undefined : 'button'" @click="!compact && (selectedStep = index)">
            <span class="step-index">{{ index + 1 }}</span>
            <span class="step-body">
              <span v-for="key in (compact ? stepHeaders.filter(name => step[name] != null) : stepHeaders)" :key="key" class="kv">
                <b>{{ labels[key] ?? key }}</b><span>{{ cell((step as Record<string, unknown>)[key]) }}</span>
              </span>
            </span>
          </component>
        </li>
      </ol>

      <section class="method-panel">
        <div v-if="!compact" class="method-panel-head">
          <h3>图示</h3>
          <span class="method-mono">{{ detail.rule_id || detail.capability_id }}</span>
        </div>
        <LearningTree v-if="treeDiagram" :diagram="treeDiagram" :label="`${detail.label} 树形图`" />
        <div v-else-if="activeDiagram?.kind === 'table'" class="method-table-wrap">
          <table>
            <thead><tr><th v-for="header in activeDiagram.headers" :key="header">{{ labels[header] ?? header }}</th></tr></thead>
            <tbody>
              <tr v-for="(row, index) in activeDiagram.rows" :key="index" :class="{ active: index === selectedStep }">
                <td v-for="(value, column) in row" :key="column">{{ value }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <ul v-else-if="activeDiagram?.kind === 'timeline'" class="method-timeline">
          <li v-for="(event, i) in activeDiagram.events" :key="i" :class="{ current: i === selectedStep }">
            <span class="dot" />
            <b>{{ event.label }}</b>
            <span>{{ event.value }}</span>
          </li>
        </ul>
        <p v-else class="method-muted">该方法没有独立图示，请以步骤表为准。</p>
      </section>
    </div>
    <StepPlayer v-if="compact" v-model="selectedStep" :count="detail.steps.length" />
    <slot name="step-actions" :index="selectedStep" />
    <details v-if="compact && (detail.limitations || detail.boundary_cases.length)" class="method-notes">
      <summary>适用条件</summary>
      <p v-if="detail.limitations">{{ detail.limitations }}</p>
      <ul v-if="detail.boundary_cases.length">
        <li v-for="item in detail.boundary_cases" :key="item">{{ item }}</li>
      </ul>
    </details>
  </section>
</template>

<style scoped>
.method-visual { display: grid; gap: 10px; min-width: 0; color: var(--text-primary); }
.method-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.method-eyebrow { margin: 0; color: var(--color-primary); font-size: 12px; font-weight: 600; }
.method-summary { margin: 4px 0 0; color: var(--text-secondary); font-size: 13px; line-height: 1.65; }
.method-chip { flex: none; padding: 3px 8px; border: 1px solid var(--bg-divider); border-radius: 999px; color: var(--text-secondary); font-size: 11px; }
.method-chip.soft { color: var(--text-tertiary); }
.method-limit { margin: 0; color: var(--color-warn, #d08a2e); font-size: 12px; line-height: 1.55; }
.method-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.method-body { display: grid; grid-template-columns: minmax(240px, 360px) minmax(0, 1fr); gap: 12px; align-items: start; }
.method-steps { display: grid; gap: 5px; max-height: 340px; margin: 0; padding: 0; overflow: auto; list-style: none; }
.method-steps button { display: flex; width: 100%; gap: 9px; padding: 7px; border: 1px solid transparent; border-radius: 8px; background: transparent; color: inherit; text-align: left; cursor: pointer; }
.method-steps button:hover, .method-steps li.active button { border-color: var(--color-primary); background: var(--accent-soft, rgba(220, 90, 150, .12)); }
.step-index { display: grid; place-items: center; flex: 0 0 22px; height: 22px; border-radius: 50%; background: var(--bg-secondary); font-size: 11px; font-weight: 700; }
.step-body { display: grid; gap: 2px; min-width: 0; }
.kv { display: flex; gap: 7px; font-size: 11.5px; line-height: 1.45; }
.kv b { flex: 0 0 auto; color: var(--text-secondary); font-weight: 600; }
.kv span { overflow-wrap: anywhere; }
.method-panel { min-width: 0; padding: 10px; border: 1px solid var(--bg-divider); border-radius: 10px; background: var(--bg-primary); }
.method-panel-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.method-panel h3 { margin: 0; font-size: 14px; }
.method-mono { overflow: hidden; color: var(--text-secondary); font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 10.5px; text-overflow: ellipsis; white-space: nowrap; }
.method-table-wrap { margin-top: 8px; overflow: auto; }
.method-table-wrap table { width: 100%; border-collapse: collapse; font-size: 11.5px; }
.method-table-wrap th, .method-table-wrap td { padding: 6px 7px; border-bottom: 1px solid var(--bg-divider); text-align: left; vertical-align: top; }
.method-table-wrap th { color: var(--text-secondary); font-weight: 600; }
.method-table-wrap tr.active td { background: var(--accent-soft, rgba(220, 90, 150, .12)); }
.method-notes { font-size: 12px; color: var(--text-secondary); }
.method-notes summary { cursor: pointer; }
.method-notes p { margin: 6px 0; }
.method-timeline { display: grid; gap: 8px; margin: 10px 0 0; padding: 0; list-style: none; }
.method-timeline li { display: flex; align-items: center; gap: 8px; font-size: 12px; }
.method-timeline .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--color-primary); }
.method-muted { color: var(--text-secondary); font-size: 12px; }
.compact .method-body { grid-template-columns: minmax(0, 1fr); }
.compact .method-steps { max-height: 220px; }
.compact .method-panel { min-height: 180px; }
@media (max-width: 760px) {
  .method-body { grid-template-columns: minmax(0, 1fr); }
}
.method-visual.compact {
  gap: 16px; padding: clamp(14px, 2vw, 24px); border-radius: 16px;
  border: 1px solid var(--bg-divider); background: var(--bg-secondary); grid-template-columns: minmax(0,1fr);
}
.compact .method-eyebrow { color: var(--text-primary); font-size: 17px; }
.compact .method-panel { order: -1; min-height: 0; border: 0; padding: 14px; overflow: auto; }
.compact .method-table-wrap { margin: 0; }
.compact .method-table-wrap table, .compact .kv, .method-timeline li { font-size: 14px; line-height: 1.65; }
.compact .method-steps { max-height: none; }
.compact .step-row { display: flex; gap: 12px; align-items: flex-start; }
.compact .step-index { color: var(--color-on-primary); background: var(--color-primary); }
.method-timeline .current { color: var(--color-primary); font-weight: 700; }
.method-timeline li:not(.current) .dot { background: var(--border-strong); }
</style>
