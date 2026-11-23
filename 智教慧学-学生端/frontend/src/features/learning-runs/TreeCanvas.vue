<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { learningExamplesApi, type VisualSpec } from '@/api/learningExamples'

const props = defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{
  submit: [payload: { spec: VisualSpec; arguments: Record<string, unknown>; mode: 'practice' | 'demo' }]
}>()

const algorithm = ref<'tree_traversal' | 'tree_inorder'>('tree_traversal')
const root = ref('A')
const rows = reactive<Array<{ node: string; left: string; right: string }>>([
  { node: 'A', left: 'B', right: 'C' },
  { node: 'B', left: 'D', right: '' },
  { node: 'C', left: '', right: '' },
  { node: 'D', left: '', right: '' },
])
const error = ref('')
const busy = ref(false)
const children = computed(() => Object.fromEntries(rows
  .filter(row => row.node.trim())
  .map(row => [row.node.trim().toUpperCase(), {
    left: row.left.trim().toUpperCase() || null,
    right: row.right.trim().toUpperCase() || null,
  }])))
const spec = computed<VisualSpec>(() => ({
  kind: 'tree', algorithm: algorithm.value, root: root.value.trim().toUpperCase(),
  children: children.value, layout: { editor: 'tree-canvas' },
}))

function addRow() {
  if (rows.length >= 8) return
  rows.push({ node: '', left: '', right: '' })
}

async function submit(mode: 'practice' | 'demo') {
  if (props.disabled || busy.value) return
  error.value = ''
  busy.value = true
  try {
    const result = await learningExamplesApi.validate(spec.value)
    if (!result.ok) {
      error.value = result.errors.join('；') || '树数据不完整'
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
  <div class="tree-canvas">
    <div class="tree-head">
      <label><span>演示</span>
        <select v-model="algorithm" :disabled="disabled">
          <option value="tree_traversal">先序/中序/后序</option>
          <option value="tree_inorder">中序逐步栈</option>
        </select>
      </label>
      <label><span>根节点</span><input v-model="root" :disabled="disabled" maxlength="1"></label>
    </div>
    <div class="tree-rows">
      <div class="tree-row head"><span>节点</span><span>左孩子</span><span>右孩子</span></div>
      <div v-for="(row, index) in rows" :key="index" class="tree-row">
        <input v-model="row.node" :disabled="disabled" maxlength="1" aria-label="节点">
        <input v-model="row.left" :disabled="disabled" maxlength="1" aria-label="左孩子">
        <input v-model="row.right" :disabled="disabled" maxlength="1" aria-label="右孩子">
      </div>
      <button type="button" :disabled="disabled || rows.length >= 8" @click="addRow">+ 添加节点</button>
    </div>
    <p v-if="error" class="tree-error" role="alert">{{ error }}</p>
    <div class="tree-actions">
      <button type="button" :disabled="disabled || busy" @click="submit('demo')">校验并演示</button>
      <button type="button" :disabled="disabled || busy" @click="submit('practice')">校验并出题</button>
    </div>
  </div>
</template>

<style scoped>
.tree-canvas { display: grid; gap: 8px; font-size: 12px; }
.tree-head { display: flex; flex-wrap: wrap; gap: 8px; }
.tree-head label { display: grid; gap: 4px; }
.tree-head span, .tree-row.head { color: var(--aly-muted, #a6adc8); }
.tree-head input, .tree-head select, .tree-row input {
  min-width: 0; padding: 6px 8px; border-radius: 7px; border: 1px solid var(--aly-border, #313244);
  background: #11111b; color: inherit;
}
.tree-rows { display: grid; gap: 5px; }
.tree-row { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6px; }
.tree-row button, .tree-rows > button { justify-self: start; padding: 5px 9px; border-radius: 7px; border: 1px dashed var(--aly-border, #313244); background: transparent; color: inherit; }
.tree-error { margin: 0; color: #f38ba8; }
.tree-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.tree-actions button { padding: 7px 12px; border-radius: 8px; border: 1px solid var(--aly-border, #313244); background: transparent; color: inherit; }
.tree-actions button:disabled { opacity: .5; }
</style>
