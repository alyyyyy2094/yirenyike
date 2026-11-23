<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import {
  allowsDirectedChoice,
  buildManualPayload,
  defaultManualForm,
  isGraphAlgorithm,
  isTreeAlgorithm,
  isWeightedAlgorithm,
  manualAlgorithmHint,
  manualAlgorithmOptions,
  needsStart,
  type ManualAlgorithm,
  type ManualExamplePayload,
  type ManualFormState,
} from './manualExample'

const props = defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{ submit: [payload: ManualExamplePayload] }>()

const algorithm = ref<ManualAlgorithm>('bfs')
const form = reactive<ManualFormState>(defaultManualForm('bfs'))
const error = ref('')

watch(algorithm, value => {
  Object.assign(form, defaultManualForm(value))
  error.value = ''
})

const graph = computed(() => isGraphAlgorithm(algorithm.value))
const weighted = computed(() => isWeightedAlgorithm(algorithm.value))
const showStart = computed(() => needsStart(algorithm.value))
const showTarget = computed(() => algorithm.value === 'shortest_path')
const showDirected = computed(() => allowsDirectedChoice(algorithm.value))
const tree = computed(() => isTreeAlgorithm(algorithm.value))
const hint = computed(() => manualAlgorithmHint(algorithm.value))

function addEdge() {
  form.edges.push({ source: '', target: '', weight: '' })
}
function removeEdge(index: number) {
  if (form.edges.length > 1) form.edges.splice(index, 1)
}
function addTreeRow() {
  form.treeRows.push({ node: '', left: '', right: '' })
}
function removeTreeRow(index: number) {
  if (form.treeRows.length > 1) form.treeRows.splice(index, 1)
}
function addQueueOperation() {
  form.queueOperations.push({ kind: 'enqueue', value: '' })
}
function removeQueueOperation(index: number) {
  if (form.queueOperations.length > 1) form.queueOperations.splice(index, 1)
}
function addStackOperation() {
  form.stackOperations.push({ kind: 'push', value: '' })
}
function removeStackOperation(index: number) {
  if (form.stackOperations.length > 1) form.stackOperations.splice(index, 1)
}

function submit() {
  error.value = ''
  try {
    emit('submit', buildManualPayload(algorithm.value, form))
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '参数校验失败'
  }
}
</script>

<template>
  <form class="manual-form" @submit.prevent="submit">
    <label class="manual-field">
      <span>演算类型</span>
      <select v-model="algorithm" :disabled="disabled" aria-label="选择演算类型">
        <option v-for="item in manualAlgorithmOptions" :key="item.value" :value="item.value">
          {{ item.label }}
        </option>
      </select>
    </label>

    <template v-if="graph">
      <div class="manual-rows" role="group" aria-label="边表">
        <div class="manual-row manual-row-head">
          <span>起点</span>
          <span>终点</span>
          <span v-if="weighted">权值</span>
          <span></span>
        </div>
        <div v-for="(row, index) in form.edges" :key="index" class="manual-row" :class="{ weighted }">
          <input v-model="row.source" maxlength="1" :disabled="disabled" aria-label="边的起点"
            @input="row.source = row.source.toUpperCase()">
          <input v-model="row.target" maxlength="1" :disabled="disabled" aria-label="边的终点"
            @input="row.target = row.target.toUpperCase()">
          <input v-if="weighted" v-model="row.weight" inputmode="numeric" maxlength="2"
            :disabled="disabled" aria-label="边的权值">
          <button type="button" class="manual-remove" :disabled="disabled || form.edges.length <= 1"
            :aria-label="`删除第 ${index + 1} 条边`" @click="removeEdge(index)">删</button>
        </div>
      </div>
      <button type="button" class="manual-add" :disabled="disabled" @click="addEdge">+ 添加边</button>
      <div class="manual-inline">
        <label v-if="showStart" class="manual-field compact">
          <span>起点</span>
          <input v-model="form.start" maxlength="1" :disabled="disabled" aria-label="起点"
            @input="form.start = form.start.toUpperCase()">
        </label>
        <label v-if="showTarget" class="manual-field compact">
          <span>终点（可选）</span>
          <input v-model="form.target" maxlength="1" :disabled="disabled" aria-label="终点"
            @input="form.target = form.target.toUpperCase()">
        </label>
        <label v-if="showDirected" class="manual-check">
          <input v-model="form.directed" type="checkbox" :disabled="disabled">
          <span>有向图</span>
        </label>
      </div>
    </template>

    <template v-else-if="tree">
      <label class="manual-field compact">
        <span>根节点</span>
        <input v-model="form.treeRoot" maxlength="1" :disabled="disabled" aria-label="根节点"
          @input="form.treeRoot = form.treeRoot.toUpperCase()">
      </label>
      <div class="manual-rows" role="group" aria-label="树节点表">
        <div class="manual-row manual-row-head tree">
          <span>节点</span><span>左孩子</span><span>右孩子</span><span></span>
        </div>
        <div v-for="(row, index) in form.treeRows" :key="index" class="manual-row tree">
          <input v-model="row.node" maxlength="1" :disabled="disabled" aria-label="节点"
            @input="row.node = row.node.toUpperCase()">
          <input v-model="row.left" maxlength="1" :disabled="disabled" aria-label="左孩子"
            @input="row.left = row.left.toUpperCase()">
          <input v-model="row.right" maxlength="1" :disabled="disabled" aria-label="右孩子"
            @input="row.right = row.right.toUpperCase()">
          <button type="button" class="manual-remove" :disabled="disabled || form.treeRows.length <= 1"
            :aria-label="`删除第 ${index + 1} 行`" @click="removeTreeRow(index)">删</button>
        </div>
      </div>
      <button type="button" class="manual-add" :disabled="disabled" @click="addTreeRow">+ 添加节点</button>
    </template>

    <label v-else-if="algorithm === 'huffman'" class="manual-field">
      <span>权值（3–6 个）</span>
      <input v-model="form.weights" :disabled="disabled" placeholder="例如 2, 3, 7, 9" aria-label="哈夫曼权值">
    </label>

    <template v-else-if="algorithm === 'circular_queue'">
      <label class="manual-field compact">
        <span>容量（2–9）</span>
        <input v-model="form.capacity" inputmode="numeric" maxlength="1" :disabled="disabled" aria-label="循环队列容量">
      </label>
      <div class="manual-rows" role="group" aria-label="队列操作">
        <div v-for="(row, index) in form.queueOperations" :key="index" class="manual-row queue">
          <select v-model="row.kind" :disabled="disabled" :aria-label="`第 ${index + 1} 项操作`">
            <option value="enqueue">入队</option>
            <option value="dequeue">出队</option>
          </select>
          <input v-model="row.value" inputmode="numeric" maxlength="3" :disabled="disabled || row.kind === 'dequeue'"
            :aria-label="`第 ${index + 1} 项入队值`" placeholder="入队值">
          <button type="button" class="manual-remove" :disabled="disabled || form.queueOperations.length <= 1"
            :aria-label="`删除第 ${index + 1} 项操作`" @click="removeQueueOperation(index)">删</button>
        </div>
      </div>
      <button type="button" class="manual-add" :disabled="disabled" @click="addQueueOperation">+ 添加操作</button>
    </template>

    <template v-else-if="algorithm === 'stack'">
      <div class="manual-rows" role="group" aria-label="栈操作">
        <div v-for="(row, index) in form.stackOperations" :key="index" class="manual-row stack">
          <select v-model="row.kind" :disabled="disabled" :aria-label="`第 ${index + 1} 项操作`">
            <option value="push">入栈</option>
            <option value="pop">出栈</option>
          </select>
          <input v-model="row.value" maxlength="1" :disabled="disabled || row.kind === 'pop'"
            :aria-label="`第 ${index + 1} 项入栈值`" placeholder="入栈值"
            @input="row.value = row.value.toUpperCase()">
          <button type="button" class="manual-remove" :disabled="disabled || form.stackOperations.length <= 1"
            :aria-label="`删除第 ${index + 1} 项操作`" @click="removeStackOperation(index)">删</button>
        </div>
      </div>
      <button type="button" class="manual-add" :disabled="disabled" @click="addStackOperation">+ 添加操作</button>
    </template>

    <template v-else-if="algorithm === 'quick_partition'">
      <label class="manual-field">
        <span>数组（2–12 个整数）</span>
        <input v-model="form.values" :disabled="disabled" placeholder="例如 5, 3, 8, 4, 2" aria-label="快排数组">
      </label>
      <label class="manual-field compact">
        <span>基准下标（从 0 开始）</span>
        <input v-model="form.pivotIndex" inputmode="numeric" maxlength="2" :disabled="disabled" aria-label="基准下标">
      </label>
    </template>

    <template v-else-if="algorithm === 'binary_search'">
      <label class="manual-field">
        <span>升序数组（2–12 个整数）</span>
        <input v-model="form.values" :disabled="disabled" placeholder="例如 1, 3, 5, 7, 9" aria-label="折半查找数组">
      </label>
      <label class="manual-field compact">
        <span>目标值</span>
        <input v-model="form.targetValue" inputmode="numeric" maxlength="3" :disabled="disabled" aria-label="折半查找目标值">
      </label>
    </template>

    <label v-else class="manual-field">
      <span>链表节点值（按顺序）</span>
      <input v-model="form.listValues" :disabled="disabled" placeholder="例如 A, B, C" aria-label="链表节点值">
    </label>

    <p class="manual-hint">{{ hint }}</p>
    <p v-if="error" class="manual-error" role="alert">{{ error }}</p>
    <button type="submit" class="manual-run" :disabled="disabled">运行演算</button>
  </form>
</template>

<style scoped>
.manual-form { display: grid; gap: 8px; min-width: 0; }
.manual-field { display: grid; gap: 4px; color: var(--text-secondary); font-size: 11.5px; }
.manual-field.compact { max-width: 150px; }
.manual-field select,
.manual-field input,
.manual-row input,
.manual-row select {
  min-width: 0;
  padding: 6px 8px;
  border: 1px solid var(--aly-border, #313244);
  border-radius: 7px;
  background: #11111b;
  color: inherit;
  font-size: 12px;
}
.manual-rows { display: grid; gap: 4px; }
.manual-row { display: grid; grid-template-columns: 1fr 1fr 44px; gap: 4px; align-items: center; }
.manual-row.weighted { grid-template-columns: 1fr 1fr 72px 44px; }
.manual-row.tree { grid-template-columns: 1fr 1fr 1fr 44px; }
.manual-row.queue,
.manual-row.stack { grid-template-columns: 92px 1fr 44px; }
.manual-row-head { color: var(--text-tertiary); font-size: 10.5px; }
.manual-row-head span { padding-left: 4px; }
.manual-inline { display: flex; flex-wrap: wrap; gap: 10px; align-items: end; }
.manual-check { display: inline-flex; gap: 5px; align-items: center; color: var(--text-secondary); font-size: 11.5px; }
.manual-check input { width: auto; }
.manual-add,
.manual-remove,
.manual-run {
  border: 1px solid var(--aly-border, #313244);
  border-radius: 7px;
  background: transparent;
  color: inherit;
  font-size: 11.5px;
}
.manual-add { justify-self: start; padding: 4px 9px; }
.manual-remove { padding: 4px 0; }
.manual-run { justify-self: start; padding: 6px 14px; border-color: var(--color-primary); color: var(--color-primary); }
.manual-add:disabled,
.manual-remove:disabled,
.manual-run:disabled { opacity: .45; }
.manual-hint { margin: 0; color: var(--text-tertiary); font-size: 10.5px; line-height: 1.5; }
.manual-error { margin: 0; color: var(--color-danger, #f38ba8); font-size: 11.5px; }
@media (max-width: 520px) {
  .manual-row.weighted { grid-template-columns: 1fr 1fr 58px 38px; }
  .manual-row.tree { grid-template-columns: 1fr 1fr 1fr 38px; }
  .manual-field.compact { max-width: none; }
}
</style>
