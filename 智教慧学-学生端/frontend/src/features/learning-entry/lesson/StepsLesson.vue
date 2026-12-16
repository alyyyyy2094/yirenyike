<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ExampleVisual from '../../learning-runs/ExampleVisual.vue'
import LessonCode from './LessonCode.vue'
import LessonEdit from './LessonEdit.vue'
import LessonModeBar from './LessonModeBar.vue'
import ValueOrderEditor from './ValueOrderEditor.vue'
import { useLessonMode } from './mode'
import type { EditField, Steps } from './layout'
import {
  binaryInsertSteps, binarySearchSteps, bubbleSortSteps, circularQueueSteps,
  complexityGrowthSteps, doublyLinkedSteps, heapSortSteps, insertionSortSteps,
  lineForStep, linkedListSteps, mergeSortSteps, queueSteps, radixSortSteps,
  selectionSortSteps, shellSortSteps, stackSteps,
  type StepRow,
} from './stepTraces'

const props = defineProps<{ scene: Steps; data?: Record<string, unknown>; canAct?: boolean }>()
const emit = defineEmits<{
  apply: [changes: Record<string, unknown>, frameId: string]
  ask: [question: string, entityIds: string[], frameId: string]
  frame: [frameId: string]
}>()

const SEARCH = new Set(['binary_search'])
const LINEAR = new Set(['stack', 'queue', 'circular_queue', 'linked_list', 'doubly_linked'])
const SORT_BUILDERS: Record<string, (values: number[]) => StepRow[]> = {
  bubble_sort: bubbleSortSteps,
  insertion_sort: insertionSortSteps,
  selection_sort: selectionSortSteps,
  shell_sort: shellSortSteps,
  binary_insert: binaryInsertSteps,
  heap_sort: heapSortSteps,
  merge_sort_full: mergeSortSteps,
  radix_sort_full: radixSortSteps,
}
const SORTING = new Set(Object.keys(SORT_BUILDERS))
const TREE_READONLY = new Set(['tree_inorder', 'tree_traversal', 'forest_traversal'])
const TREE_EDIT = new Set(['bst', 'avl_rotate', 'tree_iterative'])
const TREES = new Set([...TREE_READONLY, ...TREE_EDIT])
const GRAPHS = new Set(['prim', 'kruskal', 'topological', 'critical_path', 'bfs_shortest', 'shortest_path', 'dfs'])
const HASHES = new Set(['hash_trace', 'huffman', 'huffman_decode'])
const DEDICATED = new Set([
  ...SEARCH, ...LINEAR, ...SORTING, ...TREES, ...GRAPHS, 'kmp_next', ...HASHES, 'complexity_growth',
])
const KEY_LABELS: Record<string, string> = {
  values: '值 / 输入序列', weights: '权值', target: '目标值', text: '文本', pattern: '模式串',
  capacity: '容量', operations: '操作序列', stack_operations: '栈操作', list_values: '节点序列',
  list_operations: '顺序表操作', edges: '边', weighted_edges: '带权边', start: '起点',
  target_vertex: '终点', root: '根节点', children: '左右孩子', hash_method: '散列方法',
  tree_variant: '遍历方式', doubly_operation: '双向链表操作', doubly_target: '目标节点',
  doubly_new_value: '新节点值', pivot_index: '枢轴下标', partition_scheme: '划分口径',
  base: '进制', payload: '数据', path_method: '最短路方法', directed: '有向图',
}

const host = ref<HTMLElement>()
const visual = ref<InstanceType<typeof ExampleVisual>>()
const step = ref(0)
const algorithm = computed(() => props.scene.algorithm)
const rawData = computed<Record<string, unknown>>(() => props.data ?? {})
const initial = computed<Record<string, unknown>>(() => ({
  ...((rawData.value.parameters as Record<string, unknown> | undefined) ?? {}),
  ...(props.scene.parameters ?? {}),
}))
const has = (key: string) => key in initial.value

function applySeek(index: number) {
  visual.value?.seek(index)
  host.value?.scrollIntoView({ block: 'center', behavior: 'instant' })
}
const mode = useLessonMode(applySeek)
const { follow, previewIndex, manual, resume, toggle } = mode

const numberValues = ref<number[]>([])
const textValues = ref<string[]>([])
const targetText = ref('')
const stackOps = ref<string[]>([])
const stackKind = ref<'push' | 'pop'>('push')
const stackLabel = ref('A')
const queueOps = ref<(number | null)[]>([])
const queueKind = ref<'enqueue' | 'dequeue'>('enqueue')
const queueInput = ref('1')
const capacity = ref(3)
const doubleOp = ref<'insert_after' | 'delete'>('insert_after')
const doubleTarget = ref('')
const doubleNew = ref('')
const treeVariant = ref('')
const textValue = ref('')
const patternValue = ref('')
const hashMethod = ref('chain')
const weightedEdges = ref<{ source: string; target: string; weight: number }[]>([])
const edgeJson = ref('')
const startValue = ref('')
const targetVertex = ref('')
const addInput = ref('')
const selectedNode = ref('')
const interactiveError = ref('')
const genericPreview = ref<Record<string, unknown>>({})
const genericError = ref('')

function numList(value: unknown): number[] {
  return Array.isArray(value) ? value.map(Number).filter(Number.isInteger) : []
}
function strList(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : []
}
function opsList(value: unknown): (number | null)[] {
  if (!Array.isArray(value)) return []
  return value.map(item => {
    if (item === null || item === undefined) return null
    if (typeof item === 'number' && Number.isInteger(item)) return item
    const token = String(item).trim().toLowerCase()
    if (['dequeue', 'deque', 'out', 'null', 'none', '出队', '空'].includes(token)) return null
    const parsed = Number(token.replace(/^enqueue[:=]/, '').replace(/^in[:=]/, ''))
    return Number.isInteger(parsed) ? parsed : null
  })
}
function normalizeStackOps(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.map(raw => {
    const token = String(raw).trim().replace(/：/g, ':').toLowerCase()
    if (['pop', '出栈', '退栈'].includes(token)) return 'pop'
    if (token.startsWith('push') || token.startsWith('入栈')) {
      const label = token.replace(/^push/, '').replace(/^入栈/, '').replace(/^[:=]/, '').trim()
      return `push:${label.toUpperCase()}`
    }
    return String(raw)
  })
}
function weightedList(value: unknown) {
  if (!Array.isArray(value)) return []
  return value.map(edge => {
    const row = Array.isArray(edge) ? edge : []
    return { source: String(row[0] ?? ''), target: String(row[1] ?? ''), weight: Number(row[2] ?? 0) }
  })
}

function resetDraft() {
  const p = initial.value
  const alg = algorithm.value
  interactiveError.value = ''
  genericError.value = ''
  genericPreview.value = {}
  selectedNode.value = ''
  addInput.value = ''
  numberValues.value = alg === 'huffman' ? numList(p.weights ?? p.values) : numList(p.values)
  textValues.value = alg === 'linked_list' || alg === 'doubly_linked' ? strList(p.list_values) : []
  targetText.value = typeof p.target === 'number' ? String(p.target) : ''
  stackOps.value = normalizeStackOps(p.stack_operations)
  queueOps.value = opsList(p.operations)
  capacity.value = typeof p.capacity === 'number' ? p.capacity : 3
  doubleOp.value = p.doubly_operation === 'delete' ? 'delete' : 'insert_after'
  doubleTarget.value = typeof p.doubly_target === 'string' ? p.doubly_target : (textValues.value[0] ?? '')
  doubleNew.value = typeof p.doubly_new_value === 'string' ? p.doubly_new_value : ''
  treeVariant.value = typeof p.tree_variant === 'string' ? p.tree_variant : ''
  textValue.value = typeof p.text === 'string' ? p.text : ''
  patternValue.value = typeof p.pattern === 'string' ? p.pattern : ''
  hashMethod.value = typeof p.hash_method === 'string' ? p.hash_method : 'chain'
  weightedEdges.value = weightedList(p.weighted_edges)
  edgeJson.value = Array.isArray(p.edges) ? JSON.stringify(p.edges) : ''
  startValue.value = typeof p.start === 'string' ? p.start : ''
  targetVertex.value = typeof p.target_vertex === 'string' ? p.target_vertex : ''
  step.value = 0
  visual.value?.seek(0)
}
const sourceKey = computed(() => `${props.scene.artifact_id}|${algorithm.value}|${JSON.stringify(initial.value)}`)
watch(sourceKey, resetDraft, { immediate: true })

const isSearch = computed(() => SEARCH.has(algorithm.value))
const isSorting = computed(() => SORTING.has(algorithm.value))
const isGraph = computed(() => GRAPHS.has(algorithm.value) || has('weighted_edges') || has('edges'))
const isComplexity = computed(() => algorithm.value === 'complexity_growth')
const isKmp = computed(() => algorithm.value === 'kmp_next')
const isGeneric = computed(() => !DEDICATED.has(algorithm.value) && genericFields.value.length > 0)

function validateNumbers(list: number[], min = 2, max = 12, low = -99, high = 99): number[] {
  const values = list.map(Number)
  if (values.length < min || values.length > max || values.some(v => !Number.isInteger(v) || v < low || v > high)) {
    throw new Error(`数组需要 ${min}～${max} 个 ${low} 到 ${high} 的整数。`)
  }
  return values
}
function same(a: unknown, b: unknown) {
  return JSON.stringify(a) === JSON.stringify(b)
}
function buildPatch(candidates: Record<string, unknown>): Record<string, unknown> {
  const patch: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(candidates)) {
    if (!has(key)) continue
    if (!same(initial.value[key], value)) patch[key] = value
  }
  return patch
}

interface LocalState {
  rows: StepRow[] | null
  error: string
  changed: boolean
  patch: Record<string, unknown>
  summary: string
}

const local = computed<LocalState>(() => {
  const alg = algorithm.value
  try {
    let rows: StepRow[] | null = null
    let candidates: Record<string, unknown> = {}
    let summary = ''
    if (alg === 'binary_search') {
      const values = validateNumbers(numberValues.value)
      const target = Number(targetText.value)
      if (targetText.value.trim() === '' || !Number.isInteger(target) || target < -99 || target > 99) {
        throw new Error('目标值需要 -99 到 99 的整数。')
      }
      rows = binarySearchSteps(values, target)
      candidates = { values, target }
      summary = `目标 ${target}，数组 ${values.join('、')}`
    } else if (alg === 'stack') {
      if (!stackOps.value.length) throw new Error('至少添加一个栈操作。')
      rows = stackSteps(stackOps.value)
      candidates = { stack_operations: [...stackOps.value] }
      summary = `操作 ${stackOps.value.join(' · ')}`
    } else if (alg === 'queue') {
      if (!queueOps.value.length) throw new Error('至少添加一个队列操作。')
      rows = queueSteps(queueOps.value)
      candidates = { operations: [...queueOps.value] }
      summary = `操作 ${queueOps.value.map(v => v === null ? '出队' : `入队 ${v}`).join(' · ')}`
    } else if (alg === 'circular_queue') {
      if (!Number.isInteger(capacity.value) || capacity.value < 2 || capacity.value > 9) {
        throw new Error('循环队列容量需要 2～9 的整数。')
      }
      if (!queueOps.value.length) throw new Error('至少添加一个队列操作。')
      rows = circularQueueSteps(capacity.value, queueOps.value)
      candidates = { capacity: capacity.value, operations: [...queueOps.value] }
      summary = `容量 ${capacity.value}，${queueOps.value.length} 步操作`
    } else if (alg === 'linked_list') {
      if (!textValues.value.length) throw new Error('单链表至少保留一个节点。')
      rows = linkedListSteps(textValues.value)
      candidates = { list_values: [...textValues.value] }
      summary = `节点序列 ${textValues.value.join('→')}`
    } else if (alg === 'doubly_linked') {
      rows = doublyLinkedSteps(textValues.value, doubleOp.value, doubleTarget.value, doubleNew.value)
      candidates = {
        doubly_operation: doubleOp.value,
        doubly_target: doubleTarget.value,
        doubly_new_value: doubleNew.value,
      }
      summary = doubleOp.value === 'insert_after'
        ? `在 ${doubleTarget.value} 后插入 ${doubleNew.value}`
        : `删除 ${doubleTarget.value}`
    } else if (SORTING.has(alg)) {
      const values = validateNumbers(numberValues.value)
      rows = SORT_BUILDERS[alg]!([...values])
      candidates = { values }
      summary = `数组 ${values.join('、')}`
    } else if (TREE_EDIT.has(alg)) {
      if (alg === 'tree_iterative') {
        candidates = { tree_variant: treeVariant.value }
        summary = `遍历方式 ${treeVariant.value}`
      } else {
        const values = validateNumbers(numberValues.value)
        candidates = { values }
        if (alg === 'bst' && has('target')) {
          const target = Number(targetText.value)
          if (targetText.value.trim() === '' || !Number.isInteger(target)) throw new Error('查找目标需要整数。')
          candidates.target = target
        }
        summary = `插入序列 ${values.join('、')}`
      }
    } else if (isGraph.value) {
      if (Array.isArray(initial.value.weighted_edges)) {
        const edges: [string, string, number][] = weightedEdges.value.map(edge =>
          [edge.source, edge.target, Number(edge.weight)])
        if (edges.some(edge => !Number.isInteger(edge[2]) || edge[2] < 1 || edge[2] > 99)) {
          throw new Error('边权需要 1～99 的整数。')
        }
        candidates = { weighted_edges: edges }
        if (has('start') && startValue.value.trim()) candidates.start = startValue.value.trim()
        if (has('target_vertex') && targetVertex.value.trim()) candidates.target_vertex = targetVertex.value.trim()
        summary = `带权边 ${edges.length} 条${has('start') ? `，起点 ${startValue.value || '—'}` : ''}`
      } else if (has('edges')) {
        const parsed = JSON.parse(edgeJson.value || '[]')
        if (!Array.isArray(parsed) || !parsed.length || parsed.length > 12
          || parsed.some(edge => !Array.isArray(edge) || edge.length !== 2)) {
          throw new Error('边需要例如 [["A","B"],["B","C"]] 格式。')
        }
        candidates = { edges: parsed }
        if (has('start') && startValue.value.trim()) candidates.start = startValue.value.trim()
        if (has('target_vertex') && targetVertex.value.trim()) candidates.target_vertex = targetVertex.value.trim()
        summary = `边 ${parsed.length} 条`
      }
    } else if (alg === 'kmp_next') {
      if (!textValue.value.trim() || !patternValue.value.trim()) throw new Error('主串和模式串不能为空。')
      candidates = { text: textValue.value.trim(), pattern: patternValue.value.trim() }
      summary = `主串 ${textValue.value.trim()}，模式串 ${patternValue.value.trim()}`
    } else if (alg === 'hash_trace') {
      const values = validateNumbers(numberValues.value)
      if (!Number.isInteger(capacity.value) || capacity.value < 2 || capacity.value > 9) {
        throw new Error('哈希表长需要 2～9 的整数。')
      }
      candidates = { hash_method: hashMethod.value, capacity: capacity.value, values }
      summary = `${hashMethod.value}，表长 ${capacity.value}，插入 ${values.join('、')}`
    } else if (alg === 'huffman') {
      const weights = validateNumbers(numberValues.value, 3, 6, 1, 99)
      candidates = { weights }
      summary = `权值 ${weights.join('、')}`
    } else if (alg === 'huffman_decode') {
      const values = validateNumbers(numberValues.value)
      if (!textValue.value.trim()) throw new Error('编码串不能为空。')
      candidates = { values, text: textValue.value.trim() }
      summary = `权值 ${values.join('、')}，编码串 ${textValue.value.trim()}`
    } else if (isComplexity.value) {
      const sizes = validateNumbers(numberValues.value, 1, 12, 2, 99)
      rows = complexityGrowthSteps(sizes)
      candidates = { values: sizes }
      summary = `规模 ${sizes.join('、')}`
    }
    const patch = buildPatch(candidates)
    if (Object.keys(patch).length > 2) throw new Error('一次最多改两个条件。')
    return { rows, error: '', changed: Object.keys(patch).length > 0, patch, summary }
  } catch (error) {
    return {
      rows: null,
      error: error instanceof Error ? error.message : '条件格式不正确。',
      changed: false,
      patch: {},
      summary: '',
    }
  }
})

const displayData = computed<Record<string, unknown>>(() => {
  if (!local.value.rows) return rawData.value
  const data: Record<string, unknown> = { ...rawData.value, algorithm: algorithm.value, steps: local.value.rows }
  delete data.process_steps
  delete data.presentation
  return data
})
const displaySteps = computed<StepRow[]>(() => {
  const rows = displayData.value.steps
  return Array.isArray(rows) ? rows as StepRow[] : []
})
const frame = computed(() => props.scene.frames[Math.min(step.value, Math.max(0, props.scene.frames.length - 1))])
const currentStep = computed<StepRow>(() => displaySteps.value[Math.min(step.value, Math.max(0, displaySteps.value.length - 1))] ?? {})
const frameId = computed(() => frame.value?.id ?? '')
const currentLine = computed<number | null>(() => {
  if (local.value.rows) return lineForStep(props.scene.code?.template ?? '', local.value.rows[step.value] ?? {})
  return typeof frame.value?.line === 'number' ? frame.value.line : null
})
function onStep(index: number) {
  step.value = index
}
watch(step, () => emit('frame', frameId.value))

const previewLabel = computed(() => {
  const index = previewIndex.value
  if (index === null || index < 0 || index >= props.scene.frames.length) return ''
  const target = props.scene.frames[index]
  return `第 ${index + 1} 步 · ${target?.label || target?.note || ''}`
})
function seek(index: number) {
  mode.anchorSeek(index)
}
function preview(index: number | null) {
  mode.preview(index)
}

const kmpNext = computed<number[]>(() => Array.isArray(rawData.value.next)
  ? (rawData.value.next as unknown[]).map(Number) : [])
const kmpPatternIndex = computed(() => {
  const index = currentStep.value.pattern_index
  return typeof index === 'number' ? index : -1
})

const nodeOptions = computed<string[]>(() => {
  const graph = rawData.value.graph as { nodes?: unknown } | undefined
  if (graph && Array.isArray(graph.nodes)) return graph.nodes.map(String)
  const diagram = (rawData.value.diagram ?? currentStep.value.diagram) as { nodes?: unknown } | undefined
  if (diagram && Array.isArray(diagram.nodes)) {
    return (diagram.nodes as Array<{ label?: string; id?: string } | string>).map(item =>
      typeof item === 'string' ? item : String(item.label ?? item.id ?? ''))
  }
  if (algorithm.value === 'linked_list' || algorithm.value === 'doubly_linked') return textValues.value
  return []
})
const showNodePanel = computed(() => nodeOptions.value.length > 0 && (TREES.has(algorithm.value)
  || GRAPHS.has(algorithm.value) || algorithm.value === 'linked_list' || algorithm.value === 'doubly_linked'))
function askNode() {
  if (!selectedNode.value) return
  emit('ask', `解释这个节点 ${selectedNode.value} 在当前步骤中的依据。`, [selectedNode.value], frameId.value)
}

const genericFields = computed<EditField[]>(() => {
  const skip = new Set(['algorithm', 'mode', 'prediction', 'challenge', 'comparison'])
  return Object.entries(initial.value)
    .filter(([key, value]) => !skip.has(key) && value !== null && value !== undefined)
    .map(([key, value]) => ({
      key,
      label: KEY_LABELS[key] ?? key,
      value: typeof value === 'string' ? value : JSON.stringify(value),
    }))
})

const editableDedicated = computed(() => {
  const alg = algorithm.value
  if (SEARCH.has(alg) || SORTING.has(alg) || LINEAR.has(alg)) return true
  if (alg === 'bst' || alg === 'avl_rotate') return true
  if (alg === 'tree_iterative') return has('tree_variant')
  if (isGraph.value) return Array.isArray(initial.value.weighted_edges) || has('edges')
  if (alg === 'kmp_next') return has('text') && has('pattern')
  if (alg === 'hash_trace' || alg === 'huffman' || alg === 'huffman_decode') return true
  if (alg === 'complexity_growth') return true
  return false
})

const canApply = computed(() => props.canAct && editableDedicated.value && local.value.changed
  && !local.value.error && Object.keys(local.value.patch).length > 0 && Object.keys(local.value.patch).length <= 2)
const previewNote = computed(() => {
  if (local.value.error) return ''
  if (!local.value.changed) return ''
  return local.value.rows
    ? `本地预览（未提交）：${local.value.summary}。应用后由后端复核。`
    : `修改条件（未提交）：${local.value.summary}。应用后由后端复核。`
})

function setNumbers(value: (number | string)[]) {
  numberValues.value = value.map(Number)
}
function removeNumber(index: number) {
  numberValues.value.splice(index, 1)
}
function addNumber() {
  const value = Number(addInput.value)
  if (addInput.value.trim() === '' || !Number.isInteger(value)) {
    interactiveError.value = '请输入整数。'
    return
  }
  numberValues.value.push(value)
  addInput.value = ''
  interactiveError.value = ''
}
function setStrings(value: (number | string)[]) {
  textValues.value = value.map(String)
}
function removeString(index: number) {
  const removed = textValues.value[index]
  textValues.value.splice(index, 1)
  if (removed === doubleTarget.value) doubleTarget.value = textValues.value[0] ?? ''
}
function addString() {
  const value = addInput.value.trim()
  if (!value) {
    interactiveError.value = '请输入节点值。'
    return
  }
  textValues.value.push(value)
  addInput.value = ''
  interactiveError.value = ''
}
function addStackOp() {
  if (stackKind.value === 'pop') stackOps.value.push('pop')
  else {
    const label = stackLabel.value.trim().toUpperCase()
    if (!label) {
      interactiveError.value = '入栈标签不能为空。'
      return
    }
    stackOps.value.push(`push:${label}`)
  }
  interactiveError.value = ''
}
function removeStackOp(index: number) {
  stackOps.value.splice(index, 1)
}
function addQueueOp() {
  if (queueKind.value === 'dequeue') queueOps.value.push(null)
  else {
    const value = Number(queueInput.value)
    if (queueInput.value.trim() === '' || !Number.isInteger(value)) {
      interactiveError.value = '入队值需要整数。'
      return
    }
    queueOps.value.push(value)
  }
  interactiveError.value = ''
}
function removeQueueOp(index: number) {
  queueOps.value.splice(index, 1)
}
function onGenericPreview(changes: Record<string, unknown>) {
  genericPreview.value = changes
  genericError.value = Object.keys(changes).length > 2 ? '一次最多改两个条件。' : ''
}
function applyGeneric(changes: Record<string, unknown>) {
  if (Object.keys(changes).length > 2) {
    genericError.value = '一次最多改两个条件。'
    return
  }
  genericError.value = ''
  emit('apply', changes, frameId.value)
}
function applyLocal() {
  if (!canApply.value) return
  emit('apply', local.value.patch, frameId.value)
}
function resetDraftAndError() {
  resetDraft()
}
defineExpose({ seek, preview, frameId: () => frameId.value, reset: resetDraftAndError })
</script>

<template>
  <figure ref="host" class="steps-lesson" :aria-label="`教学演算工作台 ${algorithm}`">
    <ExampleVisual ref="visual" :algorithm="algorithm" :data="displayData" compact
      @step="onStep" @manual="manual" />
    <p v-if="local.error" class="note error" role="alert">{{ local.error }}</p>
    <p v-else-if="previewNote" class="note preview" role="status">{{ previewNote }}</p>
    <p v-if="interactiveError" class="note error" role="alert">{{ interactiveError }}</p>
    <LessonModeBar :follow="follow" :preview-label="previewLabel" @toggle="toggle" @resume="resume" />
    <LessonCode v-if="scene.code" :code="scene.code" :line="currentLine" />

    <div v-if="showNodePanel" class="panel node-panel">
      <span class="panel-label">点选节点追问</span>
      <button v-for="node in nodeOptions" :key="node" type="button" class="node-chip"
        :aria-pressed="selectedNode === node" :disabled="!canAct" @click="selectedNode = selectedNode === node ? '' : node">
        {{ node }}
      </button>
      <button v-if="selectedNode" type="button" class="action" @click="askNode">问节点 {{ selectedNode }}</button>
    </div>

    <div v-if="isSearch" class="panel">
      <label>有序数组
        <input :value="numberValues.join(', ')" aria-label="折半查找数组" readonly>
      </label>
      <label>目标值
        <input v-model="targetText" type="text" inputmode="numeric" aria-label="折半查找目标值">
      </label>
      <div class="inline-list">
        <input v-model="addInput" type="text" inputmode="numeric" aria-label="新增数组元素" placeholder="新增数值">
        <button type="button" :disabled="!canAct" @click="addNumber">添加</button>
        <span class="hint">可拖动或用左右方向键调整顺序（需递增）</span>
      </div>
      <ValueOrderEditor :model-value="numberValues" label="折半查找数组顺序" :disabled="!canAct" removable
        @update:model-value="setNumbers" @remove="removeNumber" />
    </div>

    <div v-else-if="algorithm === 'stack'" class="panel">
      <div class="row">
        <label>操作
          <select v-model="stackKind" aria-label="栈操作类型">
            <option value="push">入栈</option>
            <option value="pop">出栈</option>
          </select>
        </label>
        <label v-if="stackKind === 'push'">标签
          <input v-model="stackLabel" aria-label="入栈标签" maxlength="12">
        </label>
        <button type="button" :disabled="!canAct" @click="addStackOp">添加操作</button>
      </div>
      <ol v-if="stackOps.length" class="ops" aria-label="栈操作序列">
        <li v-for="(op, index) in stackOps" :key="index">
          <code>{{ op }}</code>
          <button type="button" :disabled="!canAct" :aria-label="`移除第 ${index + 1} 个操作`" @click="removeStackOp(index)">移除</button>
        </li>
      </ol>
    </div>

    <div v-else-if="algorithm === 'queue' || algorithm === 'circular_queue'" class="panel">
      <div class="row">
        <label v-if="algorithm === 'circular_queue'">容量
          <input v-model.number="capacity" type="number" min="2" max="9" aria-label="循环队列容量">
        </label>
        <label>操作
          <select v-model="queueKind" aria-label="队列操作类型">
            <option value="enqueue">入队</option>
            <option value="dequeue">出队</option>
          </select>
        </label>
        <label v-if="queueKind === 'enqueue'">数值
          <input v-model="queueInput" type="text" inputmode="numeric" aria-label="入队数值">
        </label>
        <button type="button" :disabled="!canAct" @click="addQueueOp">添加操作</button>
      </div>
      <ol v-if="queueOps.length" class="ops" aria-label="队列操作序列">
        <li v-for="(op, index) in queueOps" :key="index">
          <code>{{ op === null ? '出队' : `入队 ${op}` }}</code>
          <button type="button" :disabled="!canAct" :aria-label="`移除第 ${index + 1} 个操作`" @click="removeQueueOp(index)">移除</button>
        </li>
      </ol>
    </div>

    <div v-else-if="algorithm === 'linked_list' || algorithm === 'doubly_linked'" class="panel">
      <div v-if="algorithm === 'doubly_linked'" class="row">
        <label>操作
          <select v-model="doubleOp" aria-label="双向链表操作">
            <option value="insert_after">在目标后插入</option>
            <option value="delete">删除目标</option>
          </select>
        </label>
        <label>目标节点
          <select v-model="doubleTarget" aria-label="目标节点">
            <option v-for="node in textValues" :key="node" :value="node">{{ node }}</option>
          </select>
        </label>
        <label v-if="doubleOp === 'insert_after'">新节点值
          <input v-model="doubleNew" aria-label="新节点值" maxlength="12">
        </label>
      </div>
      <ValueOrderEditor :model-value="textValues" label="链表节点顺序" :disabled="!canAct" removable
        @update:model-value="setStrings" @remove="removeString" />
      <div class="inline-list">
        <input v-model="addInput" aria-label="新增节点值" placeholder="新节点值" maxlength="12">
        <button type="button" :disabled="!canAct" @click="addString">添加节点</button>
        <span class="hint">单链表通过改节点序列表示插入/删除；双链表同时显示 next/prev 更新</span>
      </div>
    </div>

    <div v-else-if="isSorting || algorithm === 'bst' || algorithm === 'avl_rotate' || algorithm === 'huffman' || algorithm === 'hash_trace' || algorithm === 'complexity_growth'" class="panel">
      <div v-if="algorithm === 'hash_trace'" class="row">
        <label>散列方法
          <select v-model="hashMethod" aria-label="散列方法">
            <option value="chain">链地址法</option>
            <option value="quadratic">二次探测</option>
            <option value="double">双重散列</option>
            <option value="rehash">再散列</option>
          </select>
        </label>
        <label>表长
          <input v-model.number="capacity" type="number" min="2" max="9" aria-label="哈希表长">
        </label>
      </div>
      <label v-if="algorithm === 'bst' && has('target')">查找目标
        <input v-model="targetText" type="text" inputmode="numeric" aria-label="二叉排序树查找目标">
      </label>
      <ValueOrderEditor :model-value="numberValues" :label="`${algorithm} 数值或插入序列`" :disabled="!canAct" removable
        @update:model-value="setNumbers" @remove="removeNumber" />
      <div class="inline-list">
        <input v-model="addInput" type="text" inputmode="numeric" aria-label="新增数值" placeholder="数值">
        <button type="button" :disabled="!canAct" @click="addNumber">添加数值</button>
        <span v-if="isSorting" class="hint">可拖拽或按左右方向键调整顺序；更改后本地复算</span>
        <span v-else-if="algorithm === 'bst' || algorithm === 'avl_rotate'" class="hint">拖拽调整插入顺序；应用后由后端复算树形与旋转</span>
        <span v-else class="hint">说明：哈希/哈夫曼与输入序列修改后由后端复核</span>
      </div>
    </div>

    <div v-else-if="algorithm === 'tree_iterative' && has('tree_variant')" class="panel">
      <label>遍历方式
        <select v-model="treeVariant" aria-label="非递归遍历方式">
          <option value="preorder_iterative">先序非递归</option>
          <option value="inorder_iterative">中序非递归</option>
          <option value="postorder_iterative">后序非递归</option>
          <option value="threaded_inorder">中序线索化</option>
        </select>
      </label>
    </div>

    <div v-else-if="isGraph && (Array.isArray(initial.weighted_edges) || has('edges'))" class="panel">
      <template v-if="Array.isArray(initial.weighted_edges)">
        <span class="panel-label">带权边（改权值后由后端复算）</span>
        <div class="edge-list">
          <label v-for="(edge, index) in weightedEdges" :key="index">
            {{ edge.source }} → {{ edge.target }} 权值
            <input v-model.number="edge.weight" type="number" min="1" max="99" :aria-label="`边 ${edge.source} 到 ${edge.target} 的权值`">
          </label>
        </div>
      </template>
      <template v-else>
        <label>边（JSON）
          <input v-model="edgeJson" aria-label="有向边 JSON" maxlength="1200">
        </label>
      </template>
      <div class="row">
        <label v-if="has('start')">起点
          <input v-model="startValue" aria-label="图算法起点" maxlength="4">
        </label>
        <label v-if="has('target_vertex')">终点
          <input v-model="targetVertex" aria-label="图算法终点" maxlength="4">
        </label>
      </div>
    </div>

    <div v-else-if="isKmp" class="panel">
      <div class="row">
        <label>主串
          <input v-model="textValue" aria-label="KMP 主串" maxlength="80">
        </label>
        <label>模式串
          <input v-model="patternValue" aria-label="KMP 模式串" maxlength="80">
        </label>
      </div>
      <div v-if="kmpNext.length" class="next-table" aria-label="next 数组">
        <span v-for="(value, index) in kmpNext" :key="index" :class="{ active: index === kmpPatternIndex }">
          next[{{ index }}]={{ value }}
        </span>
      </div>
    </div>

    <div v-else-if="algorithm === 'huffman_decode'" class="panel">
      <label>编码串
        <input v-model="textValue" aria-label="哈夫曼编码串" maxlength="80">
      </label>
      <ValueOrderEditor :model-value="numberValues" label="哈夫曼权值" :disabled="!canAct" removable
        @update:model-value="setNumbers" @remove="removeNumber" />
      <div class="inline-list">
        <input v-model="addInput" type="text" inputmode="numeric" aria-label="新增权值" placeholder="权值">
        <button type="button" :disabled="!canAct" @click="addNumber">添加权值</button>
      </div>
    </div>

    <div v-if="isGeneric" class="panel">
      <span class="panel-label">修改条件（JSON 数组）</span>
      <LessonEdit :fields="genericFields" :disabled="!canAct" @preview="onGenericPreview" @apply="applyGeneric" />
      <p v-if="genericError" class="note error" role="alert">{{ genericError }}</p>
      <p v-else-if="Object.keys(genericPreview).length" class="note preview" role="status">
        修改条件（未提交）：将修改 {{ Object.keys(genericPreview).join('、') }}。应用后由后端复核。
      </p>
    </div>

    <div v-if="editableDedicated" class="actions">
      <button type="button" class="apply" :disabled="!canApply" @click="applyLocal">应用并生成新版本</button>
      <button v-if="local.changed || local.error" type="button" class="reset" :disabled="!canAct" @click="resetDraft">撤销本地改动</button>
    </div>
  </figure>
</template>

<style scoped>
.steps-lesson { margin: 0; display: grid; gap: 8px; min-width: 0; max-width: 100%; color: var(--text-primary); font-size: 14px; }
.panel { display: grid; gap: 6px; min-width: 0; padding: 8px; border: 1px solid var(--border-subtle); border-radius: 9px; background: var(--bg-secondary); font-size: 13px; }
.panel-label { color: var(--text-secondary); font-size: 12px; }
.row { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: end; }
.inline-list { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
label { display: grid; gap: 2px; font-size: 12px; color: var(--text-secondary); }
input, select { min-height: 30px; padding: 3px 7px; border: 1px solid var(--border-subtle); border-radius: 6px; background: var(--bg-content); color: var(--text-primary); font: inherit; }
.panel button, .actions button, .node-panel button, .ops button { padding: 4px 8px; border: 0; border-radius: 7px; background: var(--accent-soft); color: var(--color-primary); font: 600 12px var(--font-sans); cursor: pointer; }
.panel button:disabled, .actions button:disabled { opacity: .5; cursor: not-allowed; }
.ops { margin: 0; padding-inline-start: 20px; display: grid; gap: 4px; }
.ops li { display: flex; align-items: center; gap: 8px; }
.ops code { font-family: var(--font-code); }
.node-panel { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.node-chip[aria-pressed='true'] { outline: 2px solid var(--color-primary); }
.edge-list { display: grid; gap: 4px 10px; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); }
.edge-list label { display: flex; align-items: center; gap: 4px; color: var(--text-primary); }
.edge-list input { width: 60px; }
.next-table { display: flex; flex-wrap: wrap; gap: 4px; font-size: 12px; }
.next-table span { padding: 2px 6px; border: 1px solid var(--border-subtle); border-radius: 6px; font-family: var(--font-code); }
.next-table span.active { border-color: var(--color-primary); background: var(--accent-soft); color: var(--color-primary); }
.hint { color: var(--text-secondary); font-size: 12px; }
.note { margin: 0; padding: 6px 9px; border-left: 3px solid var(--color-primary); background: var(--accent-soft); font-size: 13px; }
.note.error { border-left-color: var(--orange); background: var(--bg-secondary); color: var(--orange); }
.actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.actions .reset { border: 1px solid var(--border-subtle); background: none; color: var(--text-secondary); }
</style>
