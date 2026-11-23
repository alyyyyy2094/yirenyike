<script setup lang="ts">
import { computed, ref } from 'vue'
import { learningExamplesApi, type VisualSpec } from '@/api/learningExamples'

const props = defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{
  submit: [payload: { spec: VisualSpec; arguments: Record<string, unknown>; mode: 'practice' | 'demo' }]
}>()

const structure = ref<'stack' | 'queue' | 'circular_queue' | 'array' | 'weights' | 'linked_list'>('circular_queue')
const arrayAlgorithm = ref<'quick_partition' | 'binary_search'>('quick_partition')
const capacity = ref('4')
const operations = ref('1, 2, out, 3')
const values = ref('5, 3, 8, 4, 2')
const target = ref('7')
const error = ref('')
const busy = ref(false)

const spec = computed<VisualSpec>(() => {
  if (structure.value === 'array') {
    return {
      kind: 'array', algorithm: arrayAlgorithm.value,
      values: values.value.split(/[,，\s]+/).map(Number).filter(Number.isFinite),
      pivot_index: 0, partition_scheme: 'pit',
      target: Number.parseInt(target.value || '0', 10),
    }
  }
  if (structure.value === 'weights') {
    return {
      kind: 'weights',
      weights: values.value.split(/[,，\s]+/).map(Number).filter(value => Number.isFinite(value)),
    }
  }
  if (structure.value === 'linked_list') {
    return {
      kind: 'linear', structure: 'linked_list',
      values: values.value.split(/[,，\s]+/).map(item => item.trim()).filter(Boolean),
    }
  }
  const ops = operations.value.split(/[,，\s]+/).filter(Boolean).map(item => {
    const text = item.trim().toLowerCase()
    if (['out', 'dequeue', '出队', 'pop', 'null'].includes(text)) return null
    const number = Number.parseInt(text, 10)
    return Number.isFinite(number) ? number : item.trim()
  })
  if (structure.value === 'circular_queue') {
    return {
      kind: 'linear', structure: 'circular_queue',
      capacity: Number.parseInt(capacity.value || '4', 10), operations: ops,
    }
  }
  return { kind: 'linear', structure: structure.value, operations: ops }
})

async function submit(mode: 'practice' | 'demo') {
  if (props.disabled || busy.value) return
  error.value = ''
  busy.value = true
  try {
    const result = await learningExamplesApi.validate(spec.value)
    if (!result.ok) {
      error.value = result.errors.join('；') || '表格数据不完整'
      return
    }
    emit('submit', { spec: spec.value, arguments: result.arguments, mode })
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '校验失败'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="structure-editor">
    <label>
      <span>结构</span>
      <select v-model="structure" :disabled="disabled">
        <option value="circular_queue">循环队列</option>
        <option value="stack">栈</option>
        <option value="queue">队列</option>
        <option value="array">排序数组（快排划分）</option>
        <option value="weights">哈夫曼权值</option>
        <option value="linked_list">单链表</option>
      </select>
    </label>
    <label v-if="structure === 'circular_queue'">
      <span>容量</span>
      <input v-model="capacity" :disabled="disabled" inputmode="numeric" maxlength="1">
    </label>
    <label v-if="['stack', 'queue', 'circular_queue'].includes(structure)">
      <span>操作序列（入队/入栈写值，出队/出栈写 out）</span>
      <input v-model="operations" :disabled="disabled" maxlength="120">
    </label>
    <label v-else>
      <span>{{ structure === 'linked_list' ? '节点值' : structure === 'weights' ? '权值（3～6 个）' : '数组值' }}</span>
      <input v-model="values" :disabled="disabled" maxlength="120">
    </label>
    <label v-if="structure === 'array'">
      <span>数组算法</span>
      <select v-model="arrayAlgorithm" :disabled="disabled">
        <option value="quick_partition">快速排序一趟划分</option>
        <option value="binary_search">折半查找</option>
      </select>
    </label>
    <label v-if="structure === 'array' && arrayAlgorithm === 'binary_search'">
      <span>折半目标</span>
      <input v-model="target" :disabled="disabled" inputmode="numeric" maxlength="3">
    </label>
    <p v-if="error" class="structure-error" role="alert">{{ error }}</p>
    <div class="structure-actions">
      <button type="button" :disabled="disabled || busy" @click="submit('demo')">校验并演示</button>
      <button type="button" :disabled="disabled || busy" @click="submit('practice')">校验并出题</button>
    </div>
  </div>
</template>

<style scoped>
.structure-editor { display: grid; gap: 7px; font-size: 12px; }
.structure-editor label { display: grid; gap: 4px; }
.structure-editor span { color: var(--aly-muted, #a6adc8); }
.structure-editor input, .structure-editor select {
  min-width: 0; padding: 6px 8px; border-radius: 7px; border: 1px solid var(--aly-border, #313244);
  background: #11111b; color: inherit;
}
.structure-error { margin: 0; color: #f38ba8; }
.structure-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.structure-actions button { padding: 7px 12px; border-radius: 8px; border: 1px solid var(--aly-border, #313244); background: transparent; color: inherit; }
.structure-actions button:disabled { opacity: .5; }
</style>
