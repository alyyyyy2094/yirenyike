<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ExampleGraph, ExampleStep } from '@/api/learningTools'
import type { LearningTreeDiagram } from '@/api/learningRuns'
import LearningExampleGraph from './LearningExampleGraph.vue'
import LearningTree from './LearningTree.vue'
import GraphDiagram from './GraphDiagram.vue'

const props = defineProps<{ algorithm: string; data: Record<string, unknown>; compact?: boolean }>()
const index = ref(0)
watch(() => props.data, () => { index.value = 0 })

const steps = computed<Array<Record<string, any>>>(() =>
  Array.isArray(props.data.steps) ? props.data.steps as Array<Record<string, any>> : [])
const step = computed(() => steps.value[index.value] ?? null)
const stepText = computed(() => {
  const text = step.value?.text || step.value?.label
  if (text) return String(text)
  const node = step.value?.node
  if (!node) return ''
  const action = String(step.value?.action || '')
  const label = action === 'visit' ? '访问' : action === 'enter' ? '进入' : action === 'leave' ? '离开' : '处理'
  return `${label} ${node}`
})

const graph = computed<ExampleGraph | null>(() => {
  const value = props.data.graph
  if (!value || typeof value !== 'object') return null
  const raw = value as { vertices?: unknown; edges?: unknown }
  if (!Array.isArray(raw.vertices) || !Array.isArray(raw.edges)) return null
  return raw as ExampleGraph
})
const bfsStep = computed<ExampleStep | undefined>(() => step.value ? step.value as ExampleStep : undefined)

const treeDiagram = computed<LearningTreeDiagram | null>(() => {
  const value = step.value?.diagram ?? props.data.diagram
  if (!value || typeof value !== 'object') return null
  const diagram = value as LearningTreeDiagram
  return diagram.root && Array.isArray(diagram.nodes) && Array.isArray(diagram.edges) ? diagram : null
})

const queueSlots = computed(() => Array.isArray(step.value?.slots) ? step.value!.slots : [])
const stackItems = computed(() => Array.isArray(step.value?.stack) ? step.value!.stack as string[] : [])
const arrayValues = computed(() => Array.isArray(step.value?.array) ? step.value!.array as number[] : [])
const codes = computed(() => {
  const value = props.data.codes ?? step.value?.codes
  return value && typeof value === 'object' ? value as Record<string, string> : null
})

const graphDiagram = computed(() => {
  const value = props.data.graph
  if (!value || typeof value !== 'object') return null
  const raw = value as { nodes?: unknown; edges?: unknown; directed?: unknown }
  if (!Array.isArray(raw.nodes) || !Array.isArray(raw.edges)) return null
  if (raw.edges.some(edge => !edge || typeof edge !== 'object')) return null
  return raw as { nodes: string[]; edges: { source: string; target: string; weight?: number }[]; directed?: boolean }
})

const activeNodes = computed(() => {
  const active = step.value?.active
  if (typeof active === 'string') return [active]
  const order = step.value?.order
  return Array.isArray(order) ? order as string[] : []
})

const selectedEdges = computed(() => {
  const source = step.value?.selected_edges ?? props.data.selected_edges ?? props.data.critical_edges
  if (!Array.isArray(source)) return []
  return source.map(edge => {
    if (Array.isArray(edge)) return `${edge[0]}-${edge[1]}`
    if (edge && typeof edge === 'object') {
      const row = edge as { source?: string; target?: string }
      return row.source && row.target ? `${row.source}-${row.target}` : ''
    }
    return ''
  }).filter(Boolean) as string[]
})

function activeClass(position: number) {
  const low = Number(step.value?.low)
  const high = Number(step.value?.high)
  const mid = Number(step.value?.mid)
  return {
    low: Number.isInteger(low) && position === low,
    high: Number.isInteger(high) && position === high,
    mid: Number.isInteger(mid) && position === mid,
  }
}
</script>

<template>
  <section class="example-visual" :class="{ compact }" aria-label="确定性演算图示">
    <header class="example-head">
      <p class="example-title">{{ data.description || algorithm }}</p>
      <span class="example-chip">{{ algorithm }}</span>
    </header>

    <div class="example-body">
      <div class="example-figure">
        <LearningExampleGraph v-if="algorithm === 'bfs' && graph" :graph="graph" :step="bfsStep" />
        <GraphDiagram v-else-if="graphDiagram" :graph="graphDiagram" :active="activeNodes"
          :selected-edges="selectedEdges" :label="`${algorithm} 节点边图`" />
        <LearningTree v-else-if="treeDiagram" :diagram="treeDiagram" :label="`${algorithm} 图示`" />
        <div v-else-if="algorithm === 'circular_queue' && queueSlots.length" class="queue-visual">
          <div v-for="(value, slot) in queueSlots" :key="slot" class="queue-slot" :class="{ active: slot === step?.front }">
            <span class="slot-index">{{ slot }}</span>
            <strong>{{ value ?? '空' }}</strong>
          </div>
          <p>front={{ step?.front }} · rear={{ step?.rear }} · count={{ step?.count }}</p>
        </div>
        <div v-else-if="algorithm === 'stack'" class="stack-visual">
          <span v-if="!stackItems.length" class="example-muted">栈空</span>
          <span v-for="(item, position) in stackItems" :key="position" class="stack-item" :class="{ top: position === stackItems.length - 1 }">{{ item }}</span>
          <p v-if="step?.popped">出栈：{{ step.popped }}</p>
        </div>
        <div v-else-if="algorithm === 'quick_partition' && arrayValues.length" class="array-visual">
          <span v-for="(value, position) in arrayValues" :key="position" class="array-cell"
            :class="activeClass(position)">{{ value }}</span>
          <p>low={{ step?.low ?? '—' }} · high={{ step?.high ?? '—' }}<template v-if="step?.pivot_position != null"> · 基准位置 {{ step.pivot_position }}</template></p>
        </div>
        <div v-else-if="algorithm === 'binary_search'" class="binary-visual">
          <p>区间 [{{ step?.low ?? '—' }}, {{ step?.high ?? '—' }}] · mid={{ step?.mid ?? '—' }} · 比较 {{ step?.value ?? '—' }}</p>
          <span class="example-chip" :class="{ good: step?.found }">{{ step?.found ? '找到' : '未找到' }}</span>
        </div>
        <p v-else class="example-muted">当前算法没有独立图示，请以步骤说明为准。</p>
      </div>

      <div v-if="step" class="example-state" aria-live="polite">
        <p class="example-step-count">第 {{ index + 1 }} / {{ steps.length }} 步</p>
        <p>{{ stepText }}</p>
        <dl v-if="step.queue || step.order || step.visited">
          <div v-if="step.queue"><dt>队列</dt><dd>{{ (step.queue as string[]).join(' → ') || '空' }}</dd></div>
          <div v-if="step.order"><dt>已访问</dt><dd>{{ (step.order as string[]).join(' → ') || '未访问' }}</dd></div>
          <div v-if="step.visited"><dt>已访问</dt><dd>{{ (step.visited as string[]).join(' → ') || '未访问' }}</dd></div>
        </dl>
        <table v-if="codes" class="codes">
          <tbody>
            <tr v-for="(code, letter) in codes" :key="letter"><th>{{ letter }}</th><td>{{ code }}</td></tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-if="steps.length > 1" class="example-nav" aria-label="演算步骤">
      <button type="button" :disabled="index === 0" @click="index = 0">从头看</button>
      <button type="button" :disabled="index === 0" @click="index--">上一步</button>
      <button class="primary" type="button" :disabled="index + 1 >= steps.length" @click="index++">下一步</button>
    </div>
  </section>
</template>

<style scoped>
.example-visual { display: grid; gap: 8px; min-width: 0; }
.example-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; }
.example-title { margin: 0; color: var(--text-secondary); font-size: 12px; line-height: 1.55; }
.example-chip { flex: none; padding: 2px 7px; border: 1px solid var(--bg-divider); border-radius: 999px; color: var(--text-secondary); font-size: 10.5px; }
.example-chip.good { border-color: var(--green, #7bc29a); color: var(--green, #7bc29a); }
.example-body { display: grid; grid-template-columns: minmax(200px, 320px) minmax(0, 1fr); gap: 10px; align-items: start; }
.example-figure { min-width: 0; padding: 8px; border: 1px solid var(--bg-divider); border-radius: 9px; background: var(--bg-primary); }
.example-state { min-width: 0; font-size: 12px; line-height: 1.6; }
.example-step-count { margin: 0 0 4px; color: var(--text-tertiary); font-size: 11px; }
.example-state p { margin: 0 0 4px; }
.example-state dl { display: grid; gap: 3px; margin: 6px 0 0; }
.example-state dl div { display: flex; gap: 6px; }
.example-state dt { color: var(--text-secondary); }
.example-state dd { margin: 0; overflow-wrap: anywhere; }
.example-nav { display: flex; gap: 6px; }
.example-nav button { padding: 5px 9px; border: 1px solid var(--bg-divider); border-radius: 7px; background: transparent; color: inherit; font-size: 11.5px; }
.example-nav button.primary { border-color: var(--color-primary); color: var(--color-primary); }
.example-nav button:disabled { opacity: .4; }
.example-muted { color: var(--text-secondary); font-size: 12px; }
.queue-visual { display: flex; flex-wrap: wrap; gap: 5px; }
.queue-slot { display: grid; gap: 2px; min-width: 42px; padding: 5px; border: 1px solid var(--bg-divider); border-radius: 7px; text-align: center; }
.queue-slot.active { border-color: var(--color-primary); background: var(--accent-soft); }
.slot-index { color: var(--text-tertiary); font-size: 9.5px; }
.queue-visual p { flex: 1 1 100%; margin: 2px 0 0; color: var(--text-secondary); font-size: 11px; }
.stack-visual { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 4px; }
.stack-item { padding: 5px 9px; border: 1px solid var(--bg-divider); border-radius: 6px; font-size: 12px; }
.stack-item.top { border-color: var(--color-primary); background: var(--accent-soft); }
.stack-visual p { flex: 1 1 100%; margin: 2px 0 0; color: var(--text-secondary); font-size: 11px; }
.array-visual { display: flex; flex-wrap: wrap; gap: 4px; }
.array-cell { min-width: 30px; padding: 5px 7px; border: 1px solid var(--bg-divider); border-radius: 5px; text-align: center; font-size: 12px; }
.array-cell.low { border-color: var(--color-primary); }
.array-cell.high { border-color: var(--color-warn, #d08a2e); }
.array-cell.mid { background: var(--accent-soft); }
.array-visual p, .binary-visual p { flex: 1 1 100%; margin: 2px 0 0; color: var(--text-secondary); font-size: 11px; }
.binary-visual { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 12px; }
.codes { margin-top: 6px; border-collapse: collapse; font-size: 11px; }
.codes th, .codes td { padding: 3px 7px; border-bottom: 1px solid var(--bg-divider); text-align: left; }
.compact .example-body { grid-template-columns: minmax(0, 1fr); }
@media (max-width: 680px) {
  .example-body { grid-template-columns: minmax(0, 1fr); }
}
</style>
