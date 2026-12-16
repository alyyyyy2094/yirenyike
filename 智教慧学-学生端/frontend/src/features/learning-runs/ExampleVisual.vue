<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ExampleGraph, ExampleStep } from '@/api/learningTools'
import type { LearningTreeDiagram } from '@/api/learningRuns'
import LearningExampleGraph from './LearningExampleGraph.vue'
import StepPlayer from './StepPlayer.vue'
import LearningTree from './LearningTree.vue'
import GraphDiagram from './GraphDiagram.vue'
import LinkedListVisual from './LinkedListVisual.vue'
import KmpAlignment from './KmpAlignment.vue'
import LessonCheckpoint from '../learning-entry/lesson/LessonCheckpoint.vue'

const props = defineProps<{ algorithm: string; data: Record<string, unknown>; title?: string; compact?: boolean; initialStep?: number }>()
const emit = defineEmits<{ step: [index: number]; manual: [] }>()
const names: Record<string, string> = {
  bfs: 'BFS', dfs: 'DFS', prim: 'Prim', shortest_path: '最短路径', topological: '拓扑排序',
  critical_path: '关键路径', kruskal: 'Kruskal 最小生成树', bst: '二叉排序树',
  tree_traversal: '二叉树遍历对照', tree_inorder: '二叉树中序',
  huffman: '哈夫曼', circular_queue: '循环队列', queue: '普通队列', stack: '栈',
  quick_partition: '快排划分', merge_sort_full: '二路归并排序',
  binary_search: '折半查找', linked_list: '单链表', sequential_list: '顺序表',
  complexity_growth: '复杂度增长', bubble_sort: '冒泡排序', insertion_sort: '直接插入排序',
  selection_sort: '简单选择排序', shell_sort: '希尔排序', binary_insert: '折半插入排序',
  radix_sort_full: '基数排序',
  hash_trace: '散列演算', union_find: '并查集', bracket_match: '括号匹配',
  expression_eval: '表达式求值', kmp_next: 'KMP 匹配',
}
const index = ref(props.initialStep ?? 0)
watch(() => props.data, () => { index.value = props.initialStep ?? 0 })
watch(index, value => emit('step', value), { immediate: true })
const player = ref<InstanceType<typeof StepPlayer>>()
function seek(value: number) {
  index.value = Math.min(steps.value.length ? steps.value.length - 1 : 0, Math.max(0, value))
}
defineExpose({ seek, index: () => index.value })

const mergeTable = computed(() => props.algorithm === 'merge_sort_full' && props.data.presentation === 'table')
const originalMergeValues = computed(() => {
  const parameters = props.data.parameters as { values?: number[] } | undefined
  return parameters?.values ?? []
})
const recursiveMerge = computed(() => props.algorithm === 'merge_sort_full' && !mergeTable.value && Array.isArray(props.data.process_steps))
const steps = computed<Array<Record<string, any>>>(() => {
  const frames = recursiveMerge.value ? props.data.process_steps : props.data.steps
  return Array.isArray(frames) ? frames : []
})
const step = computed(() => steps.value[index.value] ?? null)
const stepText = computed(() => {
  const nodeId = step.value?.active
  if (props.algorithm === 'critical_path' && typeof nodeId === 'string') {
    const earliest = (props.data.earliest as Record<string, number> | undefined)?.[nodeId]
    const latest = (props.data.latest as Record<string, number> | undefined)?.[nodeId]
    if (typeof earliest === 'number' && typeof latest === 'number') {
      return `事件 ${nodeId} · 最早 ${earliest} · 最迟 ${latest}`
    }
  }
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
const visited = computed<string[] | null>(() => {
  const nodes = step.value?.order ?? step.value?.visited
  return Array.isArray(nodes) ? nodes : null
})

const treeDiagram = computed<LearningTreeDiagram | null>(() => {
  const value = step.value?.diagram ?? props.data.diagram
  if (!value || typeof value !== 'object') return null
  const diagram = value as LearningTreeDiagram
  return diagram.root && Array.isArray(diagram.nodes) && Array.isArray(diagram.edges) ? diagram : null
})

const queueSlots = computed(() => Array.isArray(step.value?.slots) ? step.value!.slots : [])
const queueItems = computed(() => Array.isArray(step.value?.queue) ? step.value!.queue as (string | number)[] : [])
const stackItems = computed(() => Array.isArray(step.value?.stack) ? step.value!.stack as string[] : [])
const listValues = computed(() => Array.isArray(step.value?.list_values) ? step.value!.list_values as string[] : [])
const kmpNext = computed(() => Array.isArray(props.data.next) ? props.data.next as number[] : [])
const arrayValues = computed(() => Array.isArray(step.value?.array) ? step.value!.array as number[] : [])
const stepValues = computed<number[]>(() => Array.isArray(step.value?.values)
  ? step.value!.values as number[]
  : Array.isArray(step.value?.array) ? step.value!.array as number[] : [])
const movedIndices = computed<number[]>(() => Array.isArray(step.value?.moved) ? step.value!.moved as number[] : [])
const addresses = computed<number[]>(() => Array.isArray(step.value?.addresses) ? step.value!.addresses as number[] : [])
const growthRows = computed<Array<{ name: string; order: string; count: number }>>(() =>
  Array.isArray(step.value?.counts) ? step.value!.counts as Array<{ name: string; order: string; count: number }> : [])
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
    if (Array.isArray(edge)) {
      const [source, target, weight] = edge
      return typeof weight === 'number' ? `${source}-${target}:${weight}` : `${source}-${target}`
    }
    if (edge && typeof edge === 'object') {
      const row = edge as { source?: string; target?: string; weight?: number }
      if (row.source && row.target) {
        return `${row.source}-${row.target}${row.weight == null ? '' : ':' + row.weight}`
      }
    }
    return ''
  }).filter(Boolean) as string[]
})

function checkpointValue(value: unknown): string {
  if (value === null || value === undefined) return '空'
  if (Array.isArray(value)) return value.map(item => item === null || item === undefined ? '空' : String(item)).join('、')
  return String(value)
}
const checkpoint = computed(() => {
  const list = steps.value
  const current = list[index.value]
  const next = list[index.value + 1]
  const empty = { prompt: '', options: [] as { id: string; label: string }[], answer: '' }
  if (!current || !next) return empty
  const fields: [string, string][] = [
    ['values', '下一步序列会变成什么？'],
    ['array', '下一步数组会变成什么？'],
    ['queue', '下一步队列会变成什么？'],
    ['stack', '下一步栈会变成什么？'],
    ['slots', '下一步槽位会变成什么？'],
  ]
  for (const [key, prompt] of fields) {
    if (!(key in current) || !(key in next)) continue
    const target = checkpointValue(next[key])
    const here = checkpointValue(current[key])
    if (!target || target === here) continue
    const pool: string[] = []
    for (const row of list) {
      const value = checkpointValue(row[key])
      if (value && value !== target && !pool.includes(value)) pool.push(value)
    }
    const options = [{ id: target, label: target }]
    for (const value of pool.slice(0, 3)) options.push({ id: value, label: value })
    if (options.length < 2) continue
    const shift = index.value % options.length
    return {
      prompt,
      options: [...options.slice(shift), ...options.slice(0, shift)],
      answer: target,
    }
  }
  return empty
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

const sortedIndices = computed(() => {
  const total = stepValues.value.length
  const pass = Number(step.value?.pass)
  if (!Number.isInteger(pass) || pass <= 0 || !total) return [] as number[]
  if (props.algorithm === 'bubble_sort') {
    return Array.from({ length: Math.min(pass, total) }, (_, offset) => total - 1 - offset)
  }
  if (props.algorithm === 'selection_sort') {
    return Array.from({ length: Math.min(pass, total) }, (_, offset) => offset)
  }
  if (props.algorithm === 'insertion_sort') {
    return Array.from({ length: Math.min(pass + 1, total) }, (_, offset) => offset)
  }
  return [] as number[]
})
function sortedAt(position: number) {
  return sortedIndices.value.includes(position)
}
</script>

<template>
  <section class="example-visual" :class="{ compact }" aria-label="确定性演算图示">
    <header class="example-head">
      <h3 v-if="compact" class="example-title">{{ title || names[algorithm] || '算法演算' }}</h3>
      <p v-else class="example-title">{{ data.description || title || algorithm }}</p>
      <span v-if="compact && algorithm === 'critical_path' && data.project != null" class="example-outcome">工期 {{ data.project }}</span>
    </header>

    <div class="example-body" :class="{ 'graph-step': graph && algorithm === 'bfs' }">
      <div class="example-figure">
        <template v-if="algorithm === 'bfs' && graph">
          <LearningExampleGraph :graph="graph" :step="bfsStep" />
          <div class="graph-key"><span>当前</span><span>队列中</span><span>已访问</span></div>
        </template>
        <GraphDiagram v-else-if="graphDiagram" :graph="graphDiagram" :active="activeNodes"
          :selected-edges="selectedEdges" :label="title || '图算法节点边图'"
          :legend="algorithm === 'critical_path' ? '关键活动' : algorithm === 'prim' ? '生成树边' : undefined" />
        <LearningTree v-else-if="treeDiagram" :diagram="treeDiagram" :label="`${algorithm} 图示`" />
        <div v-else-if="algorithm === 'circular_queue' && queueSlots.length" class="queue-visual">
          <div v-for="(value, slot) in queueSlots" :key="slot" class="queue-slot" :class="{ active: slot === step?.front }">
            <span class="slot-index">{{ slot }}</span>
            <strong>{{ value ?? '空' }}</strong>
          </div>
          <p>front={{ step?.front }} · rear={{ step?.rear }} · count={{ step?.count }}</p>
        </div>
        <div v-else-if="(algorithm === 'queue' || algorithm === 'huffman') && step" class="queue-visual">
          <span v-if="!queueItems.length" class="example-muted">队空</span>
          <div v-for="(value, position) in queueItems" :key="position" class="queue-slot"
            :class="{ active: algorithm === 'queue' && position === 0 }">
            <span v-if="algorithm === 'queue' && position === 0" class="slot-index">队首</span>
            <strong>{{ value }}</strong>
          </div>
        </div>
        <LinkedListVisual v-else-if="algorithm === 'linked_list' && listValues.length" :values="listValues" :active-index="step?.active_index" />
        <div v-else-if="algorithm === 'kmp_next' && step && typeof data.text === 'string' && typeof data.pattern === 'string'" class="kmp-result">
          <KmpAlignment :text="data.text" :pattern="data.pattern" :offset="step.offset"
            :text-index="step.text_index" :pattern-index="step.pattern_index" />
          <p>next = [{{ kmpNext.join(', ') }}]</p>
        </div>
        <div v-else-if="algorithm === 'stack'" class="stack-visual">
          <span v-if="!stackItems.length" class="example-muted">栈空</span>
          <span v-for="(item, position) in stackItems" :key="position" class="stack-item" :class="{ top: position === stackItems.length - 1 }">{{ item }}</span>
          <p v-if="step?.popped">出栈：{{ step.popped }}</p>
        </div>
        <table v-else-if="mergeTable" class="codes">
          <thead><tr><th scope="col">归并轮次</th><th scope="col">数组</th></tr></thead>
          <tbody>
            <tr v-if="originalMergeValues.length">
              <th scope="row">原数组</th><td>{{ originalMergeValues.join('、') }}</td>
            </tr>
            <tr v-for="row in steps" :key="row.pass">
              <th scope="row">第 {{ row.pass }} 趟</th><td>{{ row.values?.join('、') }}</td>
            </tr>
          </tbody>
        </table>
        <div v-else-if="recursiveMerge && step" class="merge-visual">
          <div v-if="step.left && step.right" class="merge-branches">
            <div v-for="(branch, branchIndex) in [step.left, step.right]" :key="branchIndex">
              <span>{{ branchIndex === 0 ? '左子表' : '右子表' }}</span>
              <div class="array-visual">
                <span v-for="(value, position) in branch" :key="position" class="array-cell">{{ value }}</span>
              </div>
            </div>
          </div>
          <div>
            <span>{{ step.phase === 'merge' ? '合并结果' : step.phase === 'split' ? '待拆分子表' : '原数组' }}</span>
            <div class="array-visual">
              <span v-for="(value, position) in arrayValues" :key="position" class="array-cell">{{ value }}</span>
            </div>
          </div>
        </div>
        <table v-else-if="algorithm === 'complexity_growth'" class="codes">
          <thead><tr><th scope="col">增长阶</th><th scope="col">理论量级（log₂）</th></tr></thead>
          <tbody>
            <tr v-for="row in growthRows" :key="row.name">
              <th scope="row">{{ row.order }}</th><td>{{ row.count }}</td>
            </tr>
          </tbody>
        </table>
        <div v-else-if="algorithm === 'sequential_list' && arrayValues.length" class="array-visual">
          <span v-for="(value, position) in arrayValues" :key="position" class="array-cell"
            :class="{ mid: movedIndices.includes(position) }">
            <small>{{ addresses[position] ?? position }}</small>{{ value }}
          </span>
        </div>
        <div v-else-if="algorithm === 'quick_partition' && arrayValues.length" class="array-visual">
          <span v-for="(value, position) in arrayValues" :key="position" class="array-cell"
            :class="activeClass(position)">
            <small v-if="step?.pivot != null">{{ position }}</small>
            {{ position === step?.hole ? '空' : value }}
          </span>
          <p><template v-if="step?.pivot != null">枢轴 {{ step.pivot }} · </template>low={{ step?.low ?? '—' }} · high={{ step?.high ?? '—' }}<template v-if="step?.pivot_position != null"> · 基准位置 {{ step.pivot_position }}</template></p>
        </div>
        <div v-else-if="algorithm === 'binary_search'" class="binary-visual">
          <p>区间 [{{ step?.low ?? '—' }}, {{ step?.high ?? '—' }}] · mid={{ step?.mid ?? '—' }} · 比较 {{ step?.value ?? '—' }}</p>
          <span class="example-chip" :class="{ good: step?.found }">{{ step?.found ? '找到' : '未找到' }}</span>
        </div>
        <div v-else-if="stepValues.length" class="array-visual">
          <span v-for="(value, position) in stepValues" :key="position" class="array-cell"
            :class="{ mid: movedIndices.includes(position), sorted: sortedAt(position),
              selected: Number(step?.selected) === position }">{{ value }}</span>
        </div>
        <p v-else class="example-muted">当前算法没有独立图示，请以步骤说明为准。</p>
      </div>

      <div v-if="step" class="example-state" aria-live="polite">
        <p v-if="stepText" :key="index">{{ stepText }}</p>
        <dl v-if="(step.queue && algorithm !== 'queue') || (visited && algorithm !== 'critical_path')">
          <div v-if="step.queue && algorithm !== 'queue'">
            <dt>队列</dt>
            <dd class="queue-strip"><span v-for="(value, i) in queueItems" :key="i">{{ value }}</span><template v-if="!queueItems.length">空</template></dd>
          </div>
          <div v-if="visited && algorithm !== 'critical_path'"><dt>{{ algorithm === 'topological' ? '已排顺序' : '已访问' }}</dt><dd>{{ visited.join(' → ') || '未访问' }}</dd></div>
        </dl>
        <table v-if="codes" class="codes">
          <tbody>
            <tr v-for="(code, letter) in codes" :key="letter"><th>{{ letter }}</th><td>{{ code }}</td></tr>
          </tbody>
        </table>
      </div>
    </div>

    <template v-if="!mergeTable && steps.length > 1">
      <StepPlayer ref="player" v-model="index" :count="steps.length" @manual="emit('manual')" />
      <div v-if="$slots['step-actions']" class="example-nav"><slot name="step-actions" :step="step" /></div>
    </template>
    <LessonCheckpoint :key="`${index}:${checkpoint.prompt}`" :prompt="checkpoint.prompt"
      :options="checkpoint.options" :answer="checkpoint.answer" />
  </section>
</template>

<style scoped>
.example-visual { display: grid; gap: 8px; min-width: 0; max-width: 100%; }
.example-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.example-title { margin: 0; min-width: 0; color: var(--text-secondary); font-size: 12px; line-height: 1.55; }
.compact .example-title { color: var(--text-primary); font-size: 14px; font-weight: 650; }
.example-outcome { color: var(--text-secondary); font-size: 12px; white-space: nowrap; }
.example-chip { flex: none; padding: 2px 7px; border: 1px solid var(--bg-divider); border-radius: 999px; color: var(--text-secondary); font-size: 10.5px; }
.example-chip.good { border-color: var(--green, #7bc29a); color: var(--green, #7bc29a); }
.example-body { display: grid; grid-template-columns: minmax(200px, 320px) minmax(0, 1fr); gap: 10px; align-items: start; }
.example-figure { min-width: 0; padding: 8px; border: 1px solid var(--bg-divider); border-radius: 9px; background: var(--bg-primary); }
.kmp-result { display: grid; gap: 5px; min-width: 0; }
.kmp-result p { margin: 0; overflow-wrap: anywhere; }
.example-state { min-width: 0; font-size: 12px; line-height: 1.6; }
.example-state p { margin: 0 0 4px; }
.example-state dl { display: grid; gap: 3px; margin: 6px 0 0; }
.example-state dl div { display: flex; gap: 6px; }
.example-state dt { color: var(--text-secondary); }
.example-state dd { margin: 0; overflow-wrap: anywhere; }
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
.merge-visual { display: grid; gap: 8px; }
.merge-branches { display: flex; flex-wrap: wrap; gap: 8px 16px; }
.array-cell { min-width: 30px; padding: 5px 7px; border: 1px solid var(--bg-divider); border-radius: 5px; text-align: center; font-size: 12px; }
.array-cell small { display: block; color: var(--text-secondary); font-size: 10px; }
.array-cell.low { border-color: var(--color-primary); }
.array-cell.high { border-color: var(--color-warn, #d08a2e); }
.array-cell.mid { background: var(--accent-soft); }
.array-cell.sorted { border-color: var(--green, #7bc29a); background: var(--bg-secondary); }
.array-cell.selected { outline: 2px solid var(--color-primary); outline-offset: 1px; }
.array-visual p, .binary-visual p { flex: 1 1 100%; margin: 2px 0 0; color: var(--text-secondary); font-size: 11px; }
.binary-visual { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 12px; }
.codes { margin-top: 6px; border-collapse: collapse; font-size: 11px; }
.codes th, .codes td { padding: 3px 7px; border-bottom: 1px solid var(--bg-divider); text-align: left; }
.compact {
  width: 100%; grid-template-columns: minmax(0,1fr); gap: 16px; padding: clamp(14px, 2vw, 24px);
  background: var(--bg-secondary); color: var(--text-primary); border: 1px solid var(--bg-divider); border-radius: 16px;
}
.compact .example-title { font-size: 17px; }
.compact .example-state { font-size: 15px; line-height: 1.75; }
.compact .example-state > p { animation: rise 230ms var(--out); }
.compact .example-body { gap: 16px; }
.compact .example-body .example-figure { padding: 20px 14px; border-radius: 12px; overflow-x: auto; }
.compact :is(.queue-visual, .stack-visual, .array-visual) { justify-content: center; align-items: stretch; gap: 8px; }
.compact :is(.queue-slot, .array-cell, .stack-item) {
  min-width: 44px; min-height: 44px; display: grid; align-content: center; text-align: center;
  padding: 8px; background-color: var(--bg-secondary); font-size: 16px; border-radius: 9px;
  transition: background-color 220ms, border-color 220ms;
}
.compact :is(.queue-slot.active, .stack-item.top, .array-cell.mid) { background-color: var(--accent-soft); border-color: var(--color-primary); }
.compact .slot-index { font-size: 12px; color: var(--color-primary); }
.compact .codes { font-size: 14px; }
.compact :is(.array-visual,.stack-visual,.queue-visual) p { font-size: 13px; text-align: center; }
.compact .example-body { grid-template-columns: minmax(0, 1fr); }
.compact .example-figure { border: 0; border-radius: 7px; }
@media (max-width: 680px) {
  .example-body { grid-template-columns: minmax(0, 1fr); }
}

.example-visual { container-type: inline-size; }
.graph-key { display: flex; justify-content: center; flex-wrap: wrap; gap: 14px; font-size: 12px; color: var(--text-secondary); }
.graph-key span { display: inline-flex; align-items: center; gap: 6px; }
.graph-key span::before { content: ''; width: 10px; height: 10px; border-radius: 50%; background: var(--color-primary); }
.graph-key span:nth-child(2)::before { border: 1px dashed var(--color-primary); background: transparent; }
.graph-key span:last-child::before { background: var(--accent-soft); border: 1px solid var(--border-strong); }
.example-state .queue-strip { display: flex; flex-wrap: wrap; gap: 5px; }
.queue-strip span { min-width: 30px; padding: 2px 6px; border-radius: 6px; text-align: center; background: var(--accent-soft); color: var(--color-primary); }
.graph-step .example-state dl { gap: 12px; margin-top: 16px; }
.graph-step .example-state dl div { flex-direction: column; }
.graph-step dt { font-size: 13px; }
.example-nav :slotted(button) { color: var(--color-primary); font-size: 14px; padding: 6px; }
@container (min-width: 560px) {
  .compact .example-body.graph-step { grid-template-columns: 1.15fr 1fr; align-items: center; gap: 24px; }
}

</style>
