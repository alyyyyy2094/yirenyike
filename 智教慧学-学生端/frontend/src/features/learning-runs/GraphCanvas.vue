<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { learningExamplesApi, type VisualSpec } from '@/api/learningExamples'

const props = defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{
  submit: [payload: { spec: VisualSpec; arguments: Record<string, unknown>; mode: 'practice' | 'demo' }]
}>()

const algorithm = ref<'bfs' | 'dfs' | 'prim' | 'topological' | 'critical_path' | 'shortest_path'>('bfs')
const directed = ref(false)
const start = ref('A')
const target = ref('')
const nodesText = ref('A,B,C,D')
const edgeRows = reactive<Array<{ source: string; target: string; weight: string }>>([
  { source: 'A', target: 'B', weight: '2' },
  { source: 'A', target: 'C', weight: '5' },
  { source: 'B', target: 'C', weight: '1' },
])
const error = ref('')
const validating = ref(false)
const weighted = computed(() => ['prim', 'critical_path', 'shortest_path'].includes(algorithm.value))

const nodes = computed(() => nodesText.value.split(/[,，\s]+/).map(item => item.trim().toUpperCase()).filter(Boolean))
const spec = computed<VisualSpec>(() => {
  const rows = edgeRows.filter(row => row.source.trim() && row.target.trim())
  const base: VisualSpec = {
    kind: 'graph', algorithm: algorithm.value, nodes: nodes.value,
    directed: directed.value, start: start.value || null,
    layout: { editor: 'graph-canvas' },
  }
  if (weighted.value) {
    base.weighted_edges = rows.map(row => [
      row.source.trim().toUpperCase(), row.target.trim().toUpperCase(),
      Number.parseInt(row.weight || '1', 10),
    ])
  } else {
    base.edges = rows.map(row => [row.source.trim().toUpperCase(), row.target.trim().toUpperCase()])
  }
  if (algorithm.value === 'shortest_path') base.target = target.value.trim().toUpperCase() || null
  return base
})

function addEdge() {
  if (edgeRows.length >= 12) return
  edgeRows.push({ source: '', target: '', weight: '1' })
}

function removeEdge(index: number) {
  edgeRows.splice(index, 1)
}

async function submit(mode: 'practice' | 'demo') {
  if (props.disabled || validating.value) return
  error.value = ''
  validating.value = true
  try {
    const result = await learningExamplesApi.validate(spec.value)
    if (!result.ok) {
      error.value = result.errors.join('；') || '画布数据不完整'
      return
    }
    emit('submit', { spec: spec.value, arguments: result.arguments, mode })
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '校验失败'
  } finally {
    validating.value = false
  }
}
</script>

<template>
  <div class="graph-canvas">
    <div class="graph-canvas-grid">
      <label>
        <span>算法</span>
        <select v-model="algorithm" :disabled="disabled">
          <option value="bfs">BFS</option>
          <option value="dfs">DFS</option>
          <option value="prim">Prim 最小生成树</option>
          <option value="topological">拓扑排序</option>
          <option value="critical_path">关键路径</option>
          <option value="shortest_path">最短路径</option>
        </select>
      </label>
      <label>
        <span>顶点（最多 6 个）</span>
        <input v-model="nodesText" :disabled="disabled" maxlength="40" placeholder="A,B,C,D">
      </label>
      <label>
        <span>起点</span>
        <input v-model="start" :disabled="disabled" maxlength="1" placeholder="A">
      </label>
      <label v-if="algorithm === 'shortest_path'">
        <span>终点</span>
        <input v-model="target" :disabled="disabled" maxlength="1" placeholder="C">
      </label>
      <label class="check">
        <input v-model="directed" type="checkbox" :disabled="disabled">
        <span>有向图</span>
      </label>
    </div>

    <div class="graph-edges">
      <div class="graph-edge-head">
        <span>起点</span><span>终点</span><span v-if="weighted">权值</span><span />
      </div>
      <div v-for="(row, index) in edgeRows" :key="index" class="graph-edge-row">
        <input v-model="row.source" :disabled="disabled" maxlength="1" aria-label="边起点">
        <input v-model="row.target" :disabled="disabled" maxlength="1" aria-label="边终点">
        <input v-if="weighted" v-model="row.weight" :disabled="disabled" inputmode="numeric" maxlength="2" aria-label="边权值">
        <button type="button" :disabled="disabled" title="删除这条边" @click="removeEdge(index)">×</button>
      </div>
      <button type="button" class="graph-add" :disabled="disabled || edgeRows.length >= 12" @click="addEdge">+ 添加边</button>
    </div>

    <p v-if="error" class="graph-error" role="alert">{{ error }}</p>
    <div class="graph-actions">
      <button type="button" :disabled="disabled || validating" @click="submit('demo')">校验并演示</button>
      <button type="button" :disabled="disabled || validating" @click="submit('practice')">校验并出题</button>
    </div>
    <small class="graph-hint">坐标和缩放只属于布局；后端只校验顶点、边、权值、起点/终点。</small>
  </div>
</template>

<style scoped>
.graph-canvas { display: grid; gap: 10px; font-size: 12px; }
.graph-canvas-grid { display: grid; gap: 8px; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); }
.graph-canvas-grid label { display: grid; gap: 4px; }
.graph-canvas-grid span { color: var(--aly-muted, #a6adc8); }
.graph-canvas-grid input, .graph-canvas-grid select, .graph-edge-row input {
  min-width: 0; padding: 6px 8px; border-radius: 7px; border: 1px solid var(--aly-border, #313244);
  background: #11111b; color: inherit;
}
.graph-canvas-grid label.check { display: flex; align-items: center; gap: 6px; }
.graph-edges { display: grid; gap: 5px; }
.graph-edge-head, .graph-edge-row { display: grid; grid-template-columns: 1fr 1fr 0.8fr 28px; gap: 6px; align-items: center; }
.graph-edge-head { color: var(--aly-muted, #a6adc8); }
.graph-edge-row button { padding: 5px; border-radius: 6px; border: 1px solid var(--aly-border, #313244); background: transparent; color: inherit; }
.graph-add { justify-self: start; padding: 5px 9px; border-radius: 7px; border: 1px dashed var(--aly-border, #313244); background: transparent; color: inherit; }
.graph-error { margin: 0; color: #f38ba8; }
.graph-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.graph-actions button { padding: 7px 12px; border-radius: 8px; border: 1px solid var(--aly-border, #313244); background: transparent; color: inherit; }
.graph-actions button:disabled { opacity: .5; }
.graph-hint { color: var(--aly-muted, #a6adc8); }
</style>
