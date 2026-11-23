<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ShortestGraph, ShortestStep } from '@/api/workspaceConversation'

const props = defineProps<{ graph: ShortestGraph; trace: ShortestStep[] }>()
const index = ref(0)
const selected = computed(() => props.trace[index.value])
const points = computed(() => Object.fromEntries(props.graph.nodes.map((v, i, nodes) => {
  const angle = -Math.PI / 2 + 2 * Math.PI * i / nodes.length
  return [v, { x: 200 + Math.cos(angle) * 145, y: 180 + Math.sin(angle) * 135 }]
})))
function line(a: string, b: string) {
  const p = points.value[a]!, q = points.value[b]!
  const length = Math.hypot(q.x - p.x, q.y - p.y) || 1
  return { x1: p.x + (q.x - p.x) * 22 / length, y1: p.y + (q.y - p.y) * 22 / length,
    x2: q.x - (q.x - p.x) * 25 / length, y2: q.y - (q.y - p.y) * 25 / length }
}
function weightLabel(a: string, b: string) {
  const p = points.value[a]!, q = points.value[b]!
  const length = Math.hypot(q.x - p.x, q.y - p.y) || 1
  return a === b ? { x: p.x + 50, y: p.y - 8 }
    : { x: (p.x + q.x) / 2 - (q.y - p.y) * 14 / length,
      y: (p.y + q.y) / 2 + (q.x - p.x) * 14 / length }
}
</script>

<template>
  <section class="shortest-visual ws-card" aria-label="最短路径带权图与逐轮演算">
    <h3>这道题的图与演算</h3>
    <p>{{ graph.directed ? '有向图' : '无向图' }} · 起点 {{ graph.start }}<template v-if="graph.target"> · 终点 {{ graph.target }}</template></p>
    <svg viewBox="0 0 400 360" role="img" aria-label="题目边表生成的带权图">
      <g v-for="(edge, edgeIndex) in graph.edges" :key="edgeIndex" class="shortest-edge">
        <path v-if="edge.source === edge.target" :d="`M ${points[edge.source]!.x+15} ${points[edge.source]!.y-15} C ${points[edge.source]!.x+70} ${points[edge.source]!.y-65}, ${points[edge.source]!.x+70} ${points[edge.source]!.y+65}, ${points[edge.source]!.x+15} ${points[edge.source]!.y+15}`" />
        <line v-else v-bind="line(edge.source, edge.target)" />
        <path v-if="graph.directed && edge.source !== edge.target" :d="`M ${line(edge.source, edge.target).x2 - 8} ${line(edge.source, edge.target).y2 - 4} L ${line(edge.source, edge.target).x2} ${line(edge.source, edge.target).y2} L ${line(edge.source, edge.target).x2 - 8} ${line(edge.source, edge.target).y2 + 4}`"
          :transform="`rotate(${Math.atan2(points[edge.target]!.y-points[edge.source]!.y, points[edge.target]!.x-points[edge.source]!.x)*180/Math.PI} ${line(edge.source, edge.target).x2} ${line(edge.source, edge.target).y2})`" />
        <text :x="weightLabel(edge.source, edge.target).x" :y="weightLabel(edge.source, edge.target).y" text-anchor="middle">{{ edge.weight }}</text>
      </g>
      <g v-for="vertex in graph.nodes" :key="vertex" :class="['shortest-node', { selected: selected?.selected === vertex }]">
        <circle :cx="points[vertex]!.x" :cy="points[vertex]!.y" r="21" />
        <text :x="points[vertex]!.x" :y="points[vertex]!.y + 5" text-anchor="middle">{{ vertex }}</text>
      </g>
    </svg>
    <label>查看轮次
      <select v-model="index" aria-label="最短路径演算轮次">
        <option v-for="(step, position) in trace" :key="position" :value="position">{{ step.label }}</option>
      </select>
    </label>
    <div v-if="selected" aria-live="polite">
      <p v-for="(change, position) in selected.changed" :key="position">{{ change }}</p>
      <table><caption>从 {{ graph.start }} 出发的当前距离</caption><thead><tr><th>顶点</th><th>距离</th><th v-if="!selected.matrix">前驱</th></tr></thead>
        <tbody><tr v-for="v in graph.nodes" :key="v"><th>{{ v }}</th><td>{{ selected.distances[v] ?? '∞' }}</td><td v-if="!selected.matrix">{{ selected.predecessors[v] ?? '—' }}</td></tr></tbody>
      </table>
      <details v-if="selected.matrix"><summary>本轮完整距离矩阵</summary>
        <table><thead><tr><th>从 / 到</th><th v-for="v in graph.nodes" :key="v">{{ v }}</th></tr></thead>
          <tbody><tr v-for="v in graph.nodes" :key="v"><th>{{ v }}</th><td v-for="u in graph.nodes" :key="u">{{ selected.matrix[v]?.[u] ?? '∞' }}</td></tr></tbody>
        </table>
      </details>
    </div>
    <p class="ws-muted">轮次按上方算法定义；第 0 轮为初始化，图来自本题边表。</p>
  </section>
</template>

<style scoped>
.shortest-visual svg { display: block; width: min(100%, 400px); margin: auto; }
.shortest-edge line, .shortest-edge path { stroke: var(--text-secondary, #9299aa); fill: none; stroke-width: 2; }
.shortest-edge text { fill: var(--text-primary); font-size: 16px; paint-order: stroke; stroke: var(--bg-secondary); stroke-width: 4px; }
.shortest-node circle { fill: var(--bg-secondary); stroke: currentColor; stroke-width: 2; }
.shortest-node.selected circle { fill: var(--color-primary); stroke: var(--color-primary); }
.shortest-node text { fill: currentColor; font-weight: 700; }
.shortest-node.selected text { fill: var(--color-on-primary); }
.shortest-visual select { max-width: 100%; margin: 8px; }
.shortest-visual table { border-collapse: collapse; margin-block: 12px; }
.shortest-visual th, .shortest-visual td { border: 1px solid var(--bg-divider); padding: 6px 12px; }
.shortest-visual details { overflow-x: auto; }
</style>
