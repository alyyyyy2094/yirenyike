<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { learningExamplesApi, type VisualSpec } from '@/api/learningExamples'
import CanvasCardLane from './CanvasCardLane.vue'
import DraggableCanvasCard from './DraggableCanvasCard.vue'
import KmpAlignment from './KmpAlignment.vue'
import HuffmanMergeCanvas from './HuffmanMergeCanvas.vue'
import { sequenceKinds, type SequenceKind } from './sequenceCanvas'

const props = defineProps<{ kind: SequenceKind; disabled?: boolean; comparing?: boolean }>()
const emit = defineEmits<{ submit: [payload: { spec: VisualSpec; mode: 'practice' | 'demo' }] }>()
type Card = { id: number; value: string | null }
type Lane = 'main' | 'pattern'
const cards = ref<Card[]>([])
const patternCards = ref<Card[]>([])
let nextId = 0
const active = ref<{ lane: Lane; id: number }>()
const algorithm = ref<'quick_partition' | 'binary_search'>('quick_partition')
const scheme = ref<'pit' | 'swap' | 'lomuto'>('pit')
const pivot = ref<number>()
const target = ref<number | string>(7)
const capacity = ref(4)
const offset = ref(0)
const validating = ref(false)
const error = ref('')
let validation = 0
watch(() => props.disabled, disabled => {
  if (disabled) {
    validation += 1
    validating.value = false
  }
})

const kinds = sequenceKinds
const kind = props.kind
const linearOperation = ['stack', 'queue', 'circular_queue'].includes(kind)
const string = kind === 'string'
const weights = kind === 'weights'
const isStack = kind === 'stack'
const isRing = kind === 'circular_queue'
const linked = kind === 'linked_list'
const insertion = isStack ? '入栈' : '入队'
const removal = isStack ? '出栈' : '出队'
const canPractice = linearOperation || weights
const tooltip = linearOperation ? '把操作卡拖到下方，再拖动其中的卡片调整执行顺序。' :
  string ? '拖动字符修改主串和模式串，也可以拖动整条模式串观察对齐。' :
  linked ? '拖动节点调整顺序，next 指针会随之改变。' :
  '拖动卡片调整顺序，点选卡片可以修改数值。'
const locked = computed(() => Boolean(props.disabled || validating.value))
const mainTitle = linearOperation ? '操作顺序' : string ? '主串' : linked ? '节点' : weights ? '初始权值' : '数组'
const limit = weights ? 6 : string ? 80 : 12
const mainCards = computed(() => cards.value.map(({ id, value }) => ({
  id, label: linearOperation ? (value === null ? removal : `${insertion} ${value}`) : value === ' ' ? '␣' : value ?? '',
  detail: kind === 'array' && algorithm.value === 'quick_partition' && pivot.value === id ? '枢轴' : undefined,
})))
const patternItems = computed(() => patternCards.value.map(({ id, value }) => ({ id, label: value === ' ' ? '␣' : value ?? '' })))
const selectedCard = computed(() => active.value && deck(active.value.lane).find(card => card.id === active.value?.id))
const text = computed(() => cards.value.map(card => card.value).join(''))
const pattern = computed(() => patternCards.value.map(card => card.value).join(''))
const numericWeights = computed(() => cards.value.map(card => Number(card.value)))
const dropArea = ref<HTMLElement>()
const overDrop = ref(false)
const preview = computed(() => {
  const slots: (string | null)[] = isRing ? Array(capacity.value).fill(null) : []
  let front = 0
  let rear = 0
  let count = 0
  for (const { value } of cards.value) {
    if (isRing) {
      if (value === null && count) {
        slots[front] = null
        front = (front + 1) % capacity.value
        count -= 1
      } else if (value !== null && count < capacity.value) {
        slots[rear] = value
        rear = (rear + 1) % capacity.value
        count += 1
      }
    } else if (value !== null) {
      slots.push(value)
    } else if (isStack) {
      slots.pop()
    } else {
      slots.shift()
    }
  }
  return { slots, front, rear, count }
})

function deck(lane: Lane) {
  return lane === 'main' ? cards.value : patternCards.value
}

function select(lane: Lane, id: number) {
  active.value = { lane, id }
  error.value = ''
}

function add(lane: Lane, value?: string | null) {
  if (locked.value) return
  const list = deck(lane)
  if (list.length >= (lane === 'main' ? limit : 40)) return
  const id = ++nextId
  const fallback = isStack || linked || string ? String.fromCharCode(65 + list.length % 26) : String(list.length + 1)
  list.push({ id, value: value === undefined ? fallback : value })
  pivot.value ??= id
  select(lane, id)
}

function move(lane: Lane, id: number, index: number) {
  const list = deck(lane)
  const from = list.findIndex(card => card.id === id)
  if (locked.value || from < 0 || from === index) return
  const [card] = list.splice(from, 1)
  list.splice(index, 0, card)
  select(lane, id)
}

function removeSelected() {
  if (!active.value || locked.value) return
  const { lane, id } = active.value
  const list = deck(lane)
  const index = list.findIndex(card => card.id === id)
  if (index < 0) return
  list.splice(index, 1)
  if (pivot.value === id) pivot.value = list[0]?.id
  offset.value = Math.min(offset.value, Math.max(0, cards.value.length - 1))
  const neighbor = list[Math.min(index, list.length - 1)]
  active.value = neighbor ? { lane, id: neighbor.id } : undefined
  error.value = ''
}

function setValue(event: Event) {
  const input = event.target as HTMLInputElement
  const card = selectedCard.value
  if (!card || card.value === null || locked.value) return
  const value = string ? input.value : input.value.trim()
  const number = Number(value)
  const numeric = kind === 'array' || weights || (linearOperation && !isStack)
  if (!value || (string && Array.from(value).length !== 1) ||
      (numeric && (!/^-?\d+$/.test(value) || number < (kind === 'array' ? -99 : 1) || number > 99))) {
    input.value = card.value
    error.value = string ? '每张卡填写一个字符。' : numeric
      ? `请输入 ${kind === 'array' ? '-99 到 99' : '1 到 99'} 的整数。`
      : '请填写卡片内容。'
    return
  }
  card.value = numeric ? String(number) : isStack ? value.toUpperCase() : value
  input.value = card.value
  error.value = ''
}

function paste(lane: Lane, event: ClipboardEvent) {
  if (!string || locked.value || event.target instanceof HTMLInputElement) return
  const value = event.clipboardData?.getData('text/plain')
  if (!value) return
  event.preventDefault()
  const list = deck(lane)
  for (const char of Array.from(value.replace(/[\r\n]/g, '')).slice(0, (lane === 'main' ? limit : 40) - list.length)) {
    add(lane, char)
  }
}

function example() {
  if (cards.value.length || patternCards.value.length) return
  const values: (string | null)[] = string ? Array.from('ABABABABC') :
    linked ? ['A', 'B', 'C'] :
    weights ? ['5', '7', '10', '15'] :
    linearOperation ? (isStack ? ['A', 'B', null, 'C'] : ['1', '2', null, '3']) :
    algorithm.value === 'binary_search' ? ['1', '3', '5', '7', '9'] : ['5', '3', '8', '4', '2']
  for (const value of values) add('main', value)
  if (string) for (const value of Array.from('ABABC')) add('pattern', value)
  active.value = undefined
}

function hitDrop({ x, y }: { x: number; y: number }) {
  const bounds = dropArea.value?.getBoundingClientRect()
  return !!bounds && x >= bounds.left && x <= bounds.right && y >= bounds.top && y <= bounds.bottom
}

function dropOperation(point: { x: number; y: number }, value?: null) {
  overDrop.value = false
  if (hitDrop(point)) add('main', value)
}

function loadQueue(spec: VisualSpec) {
  if (!isRing || spec.structure !== 'circular_queue') return
  capacity.value = spec.capacity ?? 4
  cards.value = (spec.operations ?? []).map(value => ({ id: ++nextId, value: value === null ? null : String(value) }))
  active.value = undefined
  error.value = ''
}

defineExpose({ loadQueue })

function buildSpec(): VisualSpec {
  const values = cards.value.map(card => card.value)
  if (kind === 'array') {
    if (values.length < 2) throw new Error('请至少添加两个数值。')
    if (algorithm.value === 'binary_search') {
      if (typeof target.value !== 'number' || !Number.isInteger(target.value) || Math.abs(target.value) > 99) {
        throw new Error('折半查找需要 -99 到 99 的整数目标。')
      }
      return { kind, algorithm: algorithm.value, values: values.map(Number), target: target.value }
    }
    return {
      kind, algorithm: algorithm.value, values: values.map(Number), partition_scheme: scheme.value,
      pivot_index: Math.max(0, cards.value.findIndex(card => card.id === pivot.value)),
    }
  }
  if (weights) {
    if (values.length < 3) throw new Error('哈夫曼至少需要三个权值。')
    return { kind: 'weights', weights: values.map(Number) }
  }
  if (string) {
    if (!text.value || !pattern.value) throw new Error('请在主串和模式串中分别添加字符。')
    return { kind: 'string', text: text.value, pattern: pattern.value }
  }
  if (!values.length) throw new Error(linked ? '请添加链表节点。' : '请添加操作。')
  if (kind === 'linked_list') return { kind: 'linear', structure: kind, values: values.map(String) }
  const operations = values.map(value => value === null ? (isStack ? 'pop' : null) : isStack ? `push:${value}` : Number(value))
  return { kind: 'linear', structure: kind, operations, ...(isRing && { capacity: capacity.value }) }
}

async function submit(mode: 'practice' | 'demo') {
  if (locked.value) return
  error.value = ''
  const expected = ++validation
  validating.value = true
  try {
    const spec = buildSpec()
    const result = await learningExamplesApi.validate(spec)
    if (expected !== validation || props.disabled) return
    if (!result.ok) throw new Error(result.errors.join('；') || '画布数据不完整')
    emit('submit', { spec, mode })
  } catch (cause) {
    if (expected === validation) error.value = cause instanceof Error ? cause.message : '校验失败'
  } finally {
    if (expected === validation) validating.value = false
  }
}
</script>

<template>
  <section class="sequence-canvas" :aria-label="`${kinds[kind]}编辑器`">
    <div class="canvas-controls">
      <template v-if="kind === 'array'">
        <label>算法
          <select v-model="algorithm" :disabled="locked" @change="error = ''">
            <option value="quick_partition">快排划分</option>
            <option value="binary_search">折半查找</option>
          </select>
        </label>
        <label v-if="algorithm === 'quick_partition'">划分方法
          <select v-model="scheme" :disabled="locked">
            <option value="pit">挖坑法</option><option value="swap">双指针交换法</option><option value="lomuto">Lomuto</option>
          </select>
        </label>
        <label v-else>目标值
          <input v-model.number="target" type="number" min="-99" max="99" step="1" :disabled="locked">
        </label>
      </template>
      <div v-if="isRing" class="canvas-controls" role="group" aria-label="循环队列容量">
        <span>容量 {{ capacity }}</span>
        <button type="button" aria-label="减少容量" :disabled="locked || capacity <= 2" @click="capacity--">−</button>
        <button type="button" aria-label="增加容量" :disabled="locked || capacity >= 9" @click="capacity++">+</button>
      </div>
      <button v-if="!cards.length && !patternCards.length" type="button" :disabled="locked" @click="example">载入示例</button>
    </div>
    <p class="canvas-muted">{{ tooltip }}</p>
    <div v-if="linearOperation" class="operation-tools" role="group" aria-label="操作卡片">
      <DraggableCanvasCard :label="insertion" :disabled="locked || cards.length >= limit"
        @select="add('main')" @drag="overDrop = hitDrop($event)" @drop="dropOperation" @cancel="overDrop = false" />
      <DraggableCanvasCard :label="removal" :disabled="locked || cards.length >= limit"
        @select="add('main', null)" @drag="overDrop = hitDrop($event)" @drop="dropOperation($event, null)" @cancel="overDrop = false" />
    </div>
    <div ref="dropArea" class="drop-area" :class="{ 'over-drop': overDrop }">
      <CanvasCardLane :title="mainTitle" :items="mainCards" :linked="linked" :indexed="kind === 'array' || linearOperation"
        :empty="linearOperation ? '把入、出操作拖到这里' : '添加卡片开始编辑'"
        :selected="active?.lane === 'main' ? active.id : null" :disabled="locked"
        @select="select('main', $event)" @move="(id, index) => move('main', id, index)" @paste="paste('main', $event)">
        <template v-if="!linearOperation" #tools>
          <button type="button" :disabled="locked || cards.length >= limit" @click="add('main')">
            {{ linked ? '添加节点' : string ? '添加主串字符' : weights ? '添加权值' : '添加数值' }}
          </button>
        </template>
      </CanvasCardLane>
    </div>
    <CanvasCardLane v-if="string" title="模式串" :items="patternItems" empty="添加卡片开始编辑"
      :selected="active?.lane === 'pattern' ? active.id : null" :disabled="locked"
      @select="select('pattern', $event)" @move="(id, index) => move('pattern', id, index)"
      @paste="paste('pattern', $event)">
      <template #tools>
        <button type="button" :disabled="locked || patternCards.length >= 40" @click="add('pattern')">添加模式串字符</button>
      </template>
    </CanvasCardLane>
    <div v-if="selectedCard" class="canvas-controls">
      <label v-if="selectedCard.value !== null">卡片内容
        <input :key="selectedCard.id" :value="selectedCard.value" :maxlength="string ? 2 : 24"
          :inputmode="kind === 'array' || weights || (linearOperation && !isStack) ? 'decimal' : 'text'"
          :disabled="locked" @change="setValue" @keydown.enter.prevent="($event.target as HTMLInputElement).blur()">
      </label>
      <button v-if="kind === 'array' && algorithm === 'quick_partition'" type="button" :disabled="locked || pivot === selectedCard.id"
        @click="pivot = selectedCard.id">设为枢轴</button>
      <button type="button" :disabled="locked" @click="removeSelected">删除卡片</button>
    </div>
    <div v-if="linearOperation" class="structure-preview" aria-label="编辑结果预览">
      <strong>{{ isStack ? '栈底 → 栈顶' : isRing ? '循环槽位' : '队首 → 队尾' }}</strong>
      <div class="preview-slots">
        <span v-if="!preview.slots.length" class="canvas-muted">空</span>
        <span v-for="(value, index) in preview.slots" :key="index" class="preview-slot">
          <small v-if="isRing">{{ index }}</small>{{ value ?? '空' }}
        </span>
      </div>
      <span v-if="isRing" class="canvas-muted">front={{ preview.front }} · rear={{ preview.rear }} · count={{ preview.count }}</span>
    </div>
    <KmpAlignment v-if="string && (text || pattern)" :offset="offset" :text="text" :pattern="pattern"
      :disabled="locked" editable @shift="offset = $event" />
    <HuffmanMergeCanvas v-if="weights && cards.length >= 3" :weights="numericWeights" :disabled="locked" />
    <p v-if="error" class="canvas-error" role="alert">{{ error }}</p>
    <div class="canvas-controls canvas-actions">
      <span v-if="validating" class="canvas-muted" role="status">正在校验…</span>
      <button v-if="canPractice && !comparing" type="button" :disabled="locked || !cards.length" @click="submit('practice')">校验并出题</button>
      <button type="button" class="canvas-primary" :disabled="locked || !cards.length" @click="submit('demo')">{{ comparing ? '预测变化' : '校验并演示' }}</button>
    </div>
  </section>
</template>

<style scoped>
.sequence-canvas { display: grid; gap: 10px; min-width: 0; font-size: 13px; }
.canvas-controls, .operation-tools, .preview-slots { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.canvas-controls label { display: inline-flex; align-items: center; gap: 6px; }
.canvas-controls input { width: 9ch; }
.canvas-controls :is(button, select, input), .card-lane button {
  padding: 6px 9px;
  border: 1px solid var(--bg-divider);
  border-radius: 7px;
  background: var(--bg-content);
  color: inherit;
  font: inherit;
}
.sequence-canvas button:not(:disabled):not(.drag-card) { cursor: pointer; }
.sequence-canvas button:disabled { opacity: .5; }
.canvas-muted, .canvas-error { margin: 0; }
.canvas-muted { color: var(--text-secondary); }
.canvas-error { color: var(--red); }
.drop-area { min-width: 0; border-radius: 10px; }
.over-drop { outline: 2px solid var(--color-primary); outline-offset: 3px; }
.structure-preview { display: grid; gap: 7px; min-width: 0; }
.preview-slot {
  display: inline-grid;
  justify-items: center;
  min-width: 28px;
  padding: 4px 6px;
  border: 1px solid var(--bg-divider);
  border-radius: 6px;
}
.preview-slot small { color: var(--text-secondary); }
.canvas-actions { justify-content: flex-end; }
.canvas-actions .canvas-primary { border-color: var(--accent-border); background: var(--accent-soft); color: var(--color-primary); }
</style>
