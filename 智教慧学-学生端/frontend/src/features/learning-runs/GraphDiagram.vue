<script setup lang="ts">
import { computed } from 'vue'

interface GraphEdge {
  source: string
  target: string
  weight?: number
}
interface GraphData {
  nodes: string[]
  edges: GraphEdge[]
  directed?: boolean
}

const props = defineProps<{
  graph: GraphData
  active?: string[]
  selectedEdges?: string[]
  label?: string
}>()

const points = computed(() => Object.fromEntries(props.graph.nodes.map((label, index, nodes) => {
  const angle = -Math.PI / 2 + 2 * Math.PI * index / Math.max(nodes.length, 1)
  return [label, { x: 200 + Math.cos(angle) * 145, y: 180 + Math.sin(angle) * 135 }]
})))

function line(source: string, target: string) {
  const from = points.value[source] ?? { x: 200, y: 180 }
  const to = points.value[target] ?? { x: 200, y: 180 }
  const length = Math.hypot(to.x - from.x, to.y - from.y) || 1
  return {
    x1: from.x + (to.x - from.x) * 20 / length,
    y1: from.y + (to.y - from.y) * 20 / length,
    x2: to.x - (to.x - from.x) * 24 / length,
    y2: to.y - (to.y - from.y) * 24 / length,
  }
}

function edgeKey(edge: GraphEdge) {
  return `${edge.source}->${edge.target}`
}

function isSelected(edge: GraphEdge) {
  return props.selectedEdges?.some(key =>
    key === edgeKey(edge) || key === `${edge.target}->${edge.source}`
    || key === `${edge.source}-${edge.target}` || key === `${edge.target}-${edge.source}`)
}

function labelPosition(edge: GraphEdge) {
  const from = points.value[edge.source] ?? { x: 200, y: 180 }
  const to = points.value[edge.target] ?? { x: 200, y: 180 }
  return { x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 - 6 }
}
</script>

<template>
  <figure class="graph-diagram">
    <svg viewBox="0 0 400 360" role="img" :aria-label="label || '图算法节点边图'">
      <g v-for="edge in graph.edges" :key="edgeKey(edge)" :class="{ selected: isSelected(edge) }">
        <line v-bind="line(edge.source, edge.target)" />
        <path v-if="graph.directed" class="arrow"
          :d="`M ${line(edge.source, edge.target).x2 - 8} ${line(edge.source, edge.target).y2 - 4} L ${line(edge.source, edge.target).x2} ${line(edge.source, edge.target).y2} L ${line(edge.source, edge.target).x2 - 8} ${line(edge.source, edge.target).y2 + 4}`"
          :transform="`rotate(${Math.atan2((points[edge.target]?.y ?? 0)-(points[edge.source]?.y ?? 0), (points[edge.target]?.x ?? 0)-(points[edge.source]?.x ?? 0))*180/Math.PI} ${line(edge.source, edge.target).x2} ${line(edge.source, edge.target).y2})`" />
        <text v-if="edge.weight != null" class="weight" :x="labelPosition(edge).x" :y="labelPosition(edge).y" text-anchor="middle">{{ edge.weight }}</text>
      </g>
      <g v-for="node in graph.nodes" :key="node" :class="['node', { active: active?.includes(node) }]">
        <circle :cx="points[node]?.x ?? 200" :cy="points[node]?.y ?? 180" r="20" />
        <text :x="points[node]?.x ?? 200" :y="(points[node]?.y ?? 180) + 5" text-anchor="middle">{{ node }}</text>
      </g>
    </svg>
  </figure>
</template>

<style scoped>
.graph-diagram { margin: 6px 0; }
svg { display: block; width: min(100%, 400px); margin: auto; }
line { stroke: var(--text-tertiary); stroke-width: 1.7; }
.arrow { fill: none; stroke: var(--text-tertiary); stroke-width: 1.7; }
.weight { fill: var(--text-primary); font-size: 13px; paint-order: stroke; stroke: var(--bg-primary); stroke-width: 4px; }
.selected line, .selected .arrow { stroke: var(--color-primary); stroke-width: 3; }
.node circle { fill: var(--bg-secondary); stroke: currentColor; stroke-width: 1.7; }
.node text { fill: currentColor; font-size: 13px; font-weight: 700; }
.node.active circle { fill: var(--accent-soft); stroke: var(--color-primary); stroke-width: 4; }
</style>
