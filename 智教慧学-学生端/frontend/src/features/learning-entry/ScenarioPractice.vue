<script setup lang="ts">
import { computed, ref } from 'vue'
import type { VisualSpec } from '@/api/learningExamples'
import ExampleVisual from '@/features/learning-runs/ExampleVisual.vue'

const props = defineProps<{ result: Record<string, unknown>; disabled?: boolean }>()
const emit = defineEmits<{ edit: [changes: Record<string, unknown>]; practice: [form: string]; canvas: [spec: VisualSpec]; restore: [] }>()
const names: Record<string, string> = {
  edges: '边', weighted_edges: '带权边', start: '起点', neighbor_order: '邻接顺序', directed: '有向图',
  values: '数组', operations: '操作序列', stack_operations: '栈操作', capacity: '容量',
  pivot_index: '枢轴下标', partition_scheme: '划分口径', root: '根节点', children: '左右孩子',
  target: '目标值', target_vertex: '目标节点', path_method: '最短路方法', list_values: '链表元素',
  weights: '权重', text: '主串', pattern: '模式串',
}
const practiceLabels: Record<string, string> = {
  operation: '填下一步操作', state: '填状态', fault: '找错', order: '步骤排序',
}
const parameters = computed(() => object(props.result.parameters) ?? {})
const before = computed(() => object(props.result.before))
const after = computed(() => object(props.result.after))
const forms = computed(() => {
  const available = props.result.practice_forms
  return Array.isArray(available)
    ? available.filter((form): form is string => typeof form === 'string')
    : Object.keys(practiceLabels)
})
const fields = computed(() => Object.keys(names).filter(key =>
  key in parameters.value || (key === 'neighbor_order' && parameters.value.algorithm === 'bfs')))
const canvas = computed<VisualSpec | null>(() => {
  const { algorithm, edges, start, operations, capacity } = parameters.value
  if (algorithm === 'bfs' && Array.isArray(edges) && typeof start === 'string') {
    return { kind: 'graph', algorithm, start, directed: false, edges: edges as VisualSpec['edges'] }
  }
  if (algorithm === 'circular_queue' && Array.isArray(operations) && typeof capacity === 'number') {
    return { kind: 'linear', structure: algorithm, operations, capacity }
  }
  return null
})
const field = ref('')
const editing = ref(false)
const value = ref('')
const error = ref('')
const current = computed(() => parameters.value[field.value] ?? {})
const stringField = computed(() => typeof current.value === 'string')

function object(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : undefined
}

function readField() {
  error.value = ''
  value.value = stringField.value ? String(current.value) : JSON.stringify(current.value)
}

function open() {
  editing.value = !editing.value
  if (editing.value) {
    field.value = fields.value[0] ?? ''
    readField()
  }
}

function submit() {
  if (!field.value || props.disabled) return
  try {
    const parsed = stringField.value ? value.value.trim() : JSON.parse(value.value)
    emit('edit', { [field.value]: parsed })
    editing.value = false
  } catch {
    error.value = '请保留示例中的方括号、逗号和引号格式。'
  }
}
</script>

<template>
  <div class="scenario">
    <div v-if="before && after" class="comparison">
      <details>
        <summary>查看改动前的版本</summary>
        <ExampleVisual :algorithm="String(before.algorithm)" :data="before" compact />
      </details>
      <button v-if="result.before_parameters" type="button" class="aly-btn-ghost" :disabled="disabled"
        @click="emit('restore')">恢复改动前的条件</button>
      <details open>
        <summary>查看改动后的版本</summary>
        <ExampleVisual :algorithm="String(after.algorithm)" :data="after" compact />
      </details>
    </div>

    <div v-if="fields.length || forms.length" class="actions">
      <button v-if="fields.length" type="button" class="aly-btn-ghost" :disabled="disabled" :aria-expanded="editing" @click="open">从此版本改一个条件</button>
      <button v-if="canvas" type="button" class="aly-btn-ghost" :disabled="disabled" @click="emit('canvas', canvas)">在画布修改此版本</button>
      <button v-for="form in forms" :key="form" type="button" class="aly-btn-ghost" :disabled="disabled"
        @click="emit('practice', form)">{{ practiceLabels[form] ?? form }}</button>
    </div>
    <form v-if="editing" class="editor" @submit.prevent="submit">
      <label>修改条件
        <select v-model="field" @change="readField">
          <option v-for="key in fields" :key="key" :value="key">{{ names[key] }}</option>
        </select>
      </label>
      <label>新值
        <input v-model="value" maxlength="1200" required autocomplete="off" />
      </label>
      <p v-if="field === 'neighbor_order'">例如 {"A":["C","B"]}，列出指定节点的全部邻点。</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <button type="submit" class="aly-btn-ghost" :disabled="disabled">预测变化</button>
    </form>
  </div>
</template>

<style scoped>
.scenario { flex: 1 1 100%; min-width: 0; }
.comparison { display: grid; gap: 8px; margin-bottom: 8px; }
.comparison summary { cursor: pointer; padding-block: 5px; }
.actions, .editor { display: flex; flex-wrap: wrap; gap: 8px; align-items: end; }
.editor { margin-block: 8px; }
.editor label { display: grid; gap: 4px; }
.editor label:nth-child(2) { flex: 1 1 180px; }
.editor input, .editor select { min-height: 32px; background: var(--bg-card); color: inherit; border: 1px solid var(--bg-divider); padding: 4px 8px; }
.editor p { flex-basis: 100%; margin: 0; }
</style>
