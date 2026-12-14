<script setup lang="ts">
import { computed } from 'vue'
import type { ExampleGraph, ExampleStep } from '@/api/learningTools'

const props = defineProps<{ graph: ExampleGraph; step?: ExampleStep; choices?: string[]; selected?: string }>()
const emit = defineEmits<{ select: [vertex: string] }>()
const points = computed(() => Object.fromEntries(props.graph.vertices.map((label, i, vertices) => {
  const angle = -Math.PI / 2 + 2 * Math.PI * i / vertices.length
  return [label, { x: 112 + 65 * Math.cos(angle), y: 86 + 65 * Math.sin(angle) }]
})))
const state = (vertex: string) => vertex === props.step?.active ? 'active'
  : props.step?.queue?.includes(vertex) ? 'queued' : props.step?.order?.includes(vertex) ? 'visited' : ''
function select(vertex: string) {
  if (props.choices?.includes(vertex)) emit('select', vertex)
}
</script>

<template>
  <svg class="example-graph" viewBox="0 0 224 172" role="img"
    :aria-label="'无向图。边：' + graph.edges.map(([a, b]) => a + '到' + b).join('、')">
    <line v-for="[a, b] in graph.edges" :key="a + b" :x1="points[a].x" :y1="points[a].y"
      :x2="points[b].x" :y2="points[b].y" />
    <g v-for="v in graph.vertices" :key="v" :data-vertex="v"
      :class="[state(v), { selectable: choices?.includes(v), selected: selected === v }]"
      :transform="`translate(${points[v].x} ${points[v].y})`" @click="select(v)">
      <circle r="13" /><text y="4.5">{{ v }}</text>
    </g>
  </svg>
</template>

<style scoped>
.example-graph { display: block; width: min(100%, 260px); margin: 6px auto; color: var(--text-primary); }
line { stroke: var(--text-tertiary); stroke-width: 1.4; }
circle { fill: var(--bg-secondary); stroke: currentColor; stroke-width: 1.5; }
text { text-anchor: middle; fill: currentColor; font: 650 12px var(--font-sans); }
.queued circle { stroke: var(--color-primary); stroke-dasharray: 3 2; stroke-width: 2.5; }
.visited circle { fill: var(--accent-soft); }
circle { transition: fill 220ms, stroke 220ms; }
.active circle { fill: var(--color-primary); stroke: var(--color-primary); stroke-width: 2; }
.active text { fill: var(--color-on-primary); }
.selectable { cursor: pointer; }
.selectable:hover circle, .selected circle { stroke: var(--color-primary); stroke-width: 3; }
</style>
