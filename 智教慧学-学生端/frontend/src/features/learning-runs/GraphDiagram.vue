<script setup lang="ts">
import { computed } from 'vue'

interface GraphEdge {
  source: string
  target: string
  weight?: number
}
interface Point {
  x: number
  y: number
}

const props = defineProps<{
  graph: { nodes: string[]; edges: GraphEdge[]; directed?: boolean }
  active?: string[]
  selectedEdges?: string[]
  label?: string
  legend?: string
}>()

const width = 440
const radius = 18
const centre = 220

function directedLevels(nodes: string[], edges: GraphEdge[]) {
  const indegree = new Map(nodes.map(node => [node, 0]))
  const followers = new Map(nodes.map(node => [node, [] as string[]]))
  const levels = new Map(nodes.map(node => [node, 0]))
  for (const edge of edges) {
    const outgoing = followers.get(edge.source)
    const count = indegree.get(edge.target)
    if (!outgoing || count === undefined) continue
    outgoing.push(edge.target)
    indegree.set(edge.target, count + 1)
  }
  const ready = nodes.filter(node => indegree.get(node) === 0)
  for (let cursor = 0; cursor < ready.length; cursor++) {
    const node = ready[cursor]
    for (const target of followers.get(node) || []) {
      levels.set(target, Math.max(levels.get(target)!, levels.get(node)! + 1))
      const count = indegree.get(target)! - 1
      indegree.set(target, count)
      if (count === 0) ready.push(target)
    }
  }
  return ready.length === nodes.length ? levels : null
}

const layout = computed(() => {
  const { nodes, edges, directed } = props.graph
  const levels = directed && edges.length ? directedLevels(nodes, edges) : null
  const points = new Map<string, Point>()
  if (levels) {
    const columns: string[][] = []
    for (const node of nodes) (columns[levels.get(node)!] ??= []).push(node)
    const height = Math.max(120, 72 + (Math.max(...columns.map(column => column.length)) - 1) * 58)
    for (const [columnIndex, column] of columns.entries()) {
      const x = columns.length === 1 ? centre : 39 + columnIndex * (width - 78) / (columns.length - 1)
      column.forEach((node, index) => points.set(node, {
        x,
        y: height / 2 + (index - (column.length - 1) / 2) * 58,
      }))
    }
    return { points, height, layered: true }
  }
  const height = nodes.length > 2 ? 246 : 130
  nodes.forEach((node, index) => {
    const angle = (nodes.length > 2 ? -Math.PI / 2 : Math.PI) + 2 * Math.PI * index / nodes.length
    points.set(node, nodes.length === 1 ? { x: centre, y: height / 2 } : {
      x: centre + Math.cos(angle) * 142, y: height / 2 + Math.sin(angle) * 84,
    })
  })
  return { points, height, layered: false }
})

function matches(edge: GraphEdge) {
  const keys = [`${edge.source}-${edge.target}`, `${edge.source}->${edge.target}`]
  if (!props.graph.directed) keys.push(`${edge.target}-${edge.source}`, `${edge.target}->${edge.source}`)
  return props.selectedEdges?.some(key => keys.includes(key)
    || (edge.weight != null && keys.some(pair => key === `${pair}:${edge.weight}`))) ?? false
}

function angle(from: Point, to: Point) {
  return Math.atan2(to.y - from.y, to.x - from.x) * 180 / Math.PI
}

function toward(from: Point, to: Point, distance: number) {
  const length = Math.hypot(to.x - from.x, to.y - from.y) || 1
  return { x: from.x + (to.x - from.x) * distance / length, y: from.y + (to.y - from.y) * distance / length }
}

function pair(edge: GraphEdge) {
  return [edge.source, edge.target].sort().join('\x00')
}

const edges = computed(() => {
  const grouped = new Map<string, number>()
  for (const edge of props.graph.edges) {
    const key = pair(edge)
    grouped.set(key, (grouped.get(key) || 0) + 1)
  }
  const lanes = new Map<string, number>()
  return props.graph.edges.flatMap((edge, index) => {
    const from = layout.value.points.get(edge.source)
    const to = layout.value.points.get(edge.target)
    if (!from || !to) return []
    const key = pair(edge)
    const lane = lanes.get(key) || 0
    lanes.set(key, lane + 1)
    const a = { edge, index, selected: matches(edge) }
    if (edge.source === edge.target) {
      const direction = from.x > centre ? -1 : 1
      const x = from.x + direction * 12
      const outer = from.x + direction * (56 + lane * 8)
      const y = from.y + 12
      return [{
        ...a,
        curve: `M ${x} ${from.y - 12} C ${outer} ${from.y - 40} ${outer} ${from.y + 40} ${x} ${y}`,
        line: { x1: x, y1: from.y - 12, x2: x, y2: y },
        label: { x: from.x + direction * (42 + lane * 8), y: from.y },
        rotation: angle({ x: outer, y: from.y + 40 }, { x, y }),
      }]
    }
    const length = Math.hypot(to.x - from.x, to.y - from.y) || 1
    const direction = edge.source <= edge.target ? 1 : -1
    const bend = (lane - ((grouped.get(key) || 1) - 1) / 2) * 40 * direction
    const middle = { x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 }
    const control = { x: middle.x - (to.y - from.y) * bend / length, y: middle.y + (to.x - from.x) * bend / length }
    const start = toward(from, control, radius + 1)
    const end = toward(to, control, radius + (props.graph.directed ? 3 : 1))
    return [{
      ...a,
      curve: bend ? `M ${start.x} ${start.y} Q ${control.x} ${control.y} ${end.x} ${end.y}` : '',
      line: { x1: start.x, y1: start.y, x2: end.x, y2: end.y },
      label: { x: (start.x + end.x + 2 * control.x) / 4, y: (start.y + end.y + 2 * control.y) / 4 - 8 },
      rotation: angle(control, end),
    }]
  })
})
</script>

<template>
  <figure class="graph-diagram" :class="{ layered: layout.layered }">
    <svg :viewBox="`0 0 ${width} ${layout.height}`" role="img" :aria-label="label || '图算法节点边图'">
      <g v-for="item in edges" :key="item.index" :class="{ selected: item.selected }">
        <path v-if="item.curve" class="connection" :d="item.curve" />
        <line v-else v-bind="item.line" />
        <path v-if="graph.directed" class="arrow" d="M -9 -5 L 0 0 L -9 5"
          :transform="`translate(${item.line.x2} ${item.line.y2}) rotate(${item.rotation})`" />
        <text v-if="item.edge.weight != null" class="weight" :x="item.label.x" :y="item.label.y"
          text-anchor="middle">{{ item.edge.weight }}</text>
      </g>
      <g v-for="[node, point] in layout.points" :key="node" :class="['node', { active: active?.includes(node) }]"
        :transform="`translate(${point.x} ${point.y})`">
        <circle :r="radius" />
        <text x="0" y="1" text-anchor="middle" dominant-baseline="middle">{{ node }}</text>
      </g>
    </svg>
    <figcaption v-if="legend && edges.some(item => item.selected)"><span aria-hidden="true"></span>{{ legend }}</figcaption>
  </figure>
</template>

<style scoped>
.graph-diagram { margin: 0; }
svg { display: block; width: min(100%, 480px); margin: auto; }
line, .connection, .arrow { stroke: var(--text-tertiary); stroke-width: 1.75; stroke-linecap: round; stroke-linejoin: round; fill: none; }
.weight { fill: var(--text-primary); font-size: 15px; font-weight: 600; paint-order: stroke; stroke: var(--bg-primary); stroke-width: 6px; stroke-linejoin: round; }
.selected line, .selected .connection, .selected .arrow { stroke: var(--color-primary); stroke-width: 3; }
.node circle { fill: var(--bg-secondary); stroke: var(--text-secondary); stroke-width: 1.5; }
.node text { fill: var(--text-primary); font-size: 16px; font-weight: 650; }
.node.active circle { fill: var(--accent-soft); stroke: var(--color-primary); stroke-width: 2.8; }
figcaption { display: flex; align-items: center; justify-content: flex-end; gap: 6px; margin: 0 3px 3px; color: var(--text-secondary); font-size: 11px; }
figcaption span { width: 15px; height: 2px; border-radius: 2px; background: var(--color-primary); }
</style>
