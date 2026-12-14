<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import StepPlayer from './StepPlayer.vue'
import GraphDiagram from './GraphDiagram.vue'
import type { ShortestGraph, ShortestStep } from '@/api/learningDrawing'

const props = defineProps<{ initialStep?: number; graph: ShortestGraph; trace: ShortestStep[]; compact?: boolean }>()
const index = ref(props.initialStep ?? 0)
const selected = computed(() => props.trace[index.value])
watch(() => props.trace, () => { index.value = props.initialStep ?? 0 })
</script>

<template>
  <section class="shortest-visual" :class="{ 'ws-card': !compact }" aria-label="最短路径带权图与逐轮演算">
    <h3>最短路径</h3>
    <p>{{ graph.directed ? '有向图' : '无向图' }} · 起点 {{ graph.start }}<template v-if="graph.target"> · 终点 {{ graph.target }}</template></p>
    <GraphDiagram :graph="graph" :active="selected?.selected ? [selected.selected] : []" label="最短路径带权图" />
    <label>查看轮次
      <select v-model="index" aria-label="最短路径演算轮次">
        <option v-for="(step, position) in trace" :key="position" :value="position">{{ step.label }}</option>
      </select>
    </label>
    <div v-if="selected" aria-live="polite">
      <p v-for="(change, position) in selected.changed" :key="position">{{ change }}</p>
      <table><caption>从 {{ graph.start }} 出发的当前距离</caption><thead><tr><th>顶点</th><th>距离</th><th v-if="!selected.matrix">前驱</th></tr></thead>
        <tbody><tr v-for="v in graph.nodes" :key="v" :class="{ current: v === selected.selected }"><th>{{ v }}</th><td>{{ selected.distances[v] ?? '∞' }}</td><td v-if="!selected.matrix">{{ selected.predecessors[v] ?? '—' }}</td></tr></tbody>
      </table>
      <details v-if="selected.matrix"><summary>本轮完整距离矩阵</summary>
        <table><thead><tr><th>从 / 到</th><th v-for="v in graph.nodes" :key="v">{{ v }}</th></tr></thead>
          <tbody><tr v-for="v in graph.nodes" :key="v"><th>{{ v }}</th><td v-for="u in graph.nodes" :key="u">{{ selected.matrix[v]?.[u] ?? '∞' }}</td></tr></tbody>
        </table>
      </details>
    </div>
    <StepPlayer v-model="index" :count="trace.length" />
    <p v-if="!compact" class="ws-muted">第 0 轮为初始化。</p>
  </section>
</template>

<style scoped>
.shortest-visual { max-width: 100%; min-width: 0; color: var(--text-primary); }
.shortest-visual h3 { margin: 0 0 4px; font-size: 14px; }
.shortest-visual > p { margin: 0 0 8px; color: var(--text-secondary); }
.shortest-visual .graph-diagram { border-radius: 8px; background: var(--bg-primary); }
.shortest-visual select { max-width: 100%; margin: 8px; }
.shortest-visual table { border-collapse: collapse; margin-block: 12px; }
.shortest-visual th, .shortest-visual td { border: 1px solid var(--bg-divider); padding: 6px 12px; }
.shortest-visual details { overflow-x: auto; }
.shortest-visual { padding: clamp(14px, 2vw, 24px); background: var(--bg-secondary); border: 1px solid var(--bg-divider); border-radius: 16px; font-size: 14px; }
.shortest-visual h3 { font-size: 17px; }
.shortest-visual select { padding: 6px; color: inherit; background: var(--bg-primary); border: 1px solid var(--bg-divider); border-radius: 7px; }
.shortest-visual table { width: 100%; }
.shortest-visual .current { color: var(--color-primary); background: var(--accent-soft); }
.shortest-visual > div { overflow: auto; }
.shortest-visual caption { padding-bottom: 8px; }
</style>
