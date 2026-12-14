<script setup lang="ts">
import { computed } from 'vue'
import type { LearningTreeDiagram } from '@/api/learningRuns'

const props = defineProps<{ diagram: LearningTreeDiagram; paths?: string[]; chosen?: string; label: string; visitOrder?: string[]; disabled?: boolean }>()
const emit = defineEmits<{ visit: [node: string] }>()
function visit(node: string) {
  if (props.visitOrder && !props.disabled && !props.visitOrder.includes(node)) emit('visit', node)
}
const tree = computed(() => {
  const points: Record<string, { x: number; y: number; path: string }> = {}
  const branch = new Map(props.diagram.edges.map(edge => [edge.from + ':' + edge.label, edge.to]))
  let leaves = 0
  let height = 0
  const walk = (id: string, path: string): number => {
    const children = ['0', '1'].flatMap(bit => {
      const child = branch.get(id + ':' + bit)
      return child ? [walk(child, path + bit)] : []
    })
    const x = children.length ? children.reduce((sum, item) => sum + item, 0) / children.length : 24 + leaves++ * 48
    height = Math.max(height, path.length)
    points[id] = { x, y: 24 + path.length * 47, path }
    return x
  }
  walk(props.diagram.root, '')
  return { points, width: Math.max(48, leaves * 48), height: height * 47 + 48 }
})
const lit = (path: string) => !!path && props.paths?.some(highlight => highlight.startsWith(path))
const chosen = (path: string) => !!path && props.chosen?.startsWith(path)
</script>

<template>
  <figure class="learning-tree">
    <svg :viewBox="`0 0 ${tree.width} ${tree.height}`" :style="{ maxWidth: tree.width + 'px' }"
      :role="visitOrder ? 'group' : 'img'" :aria-label="label">
      <g v-for="edge in diagram.edges" :key="edge.to" :class="{ lit: lit(tree.points[edge.to].path), chosen: chosen(tree.points[edge.to].path) }">
        <line :x1="tree.points[edge.from].x" :y1="tree.points[edge.from].y"
          :x2="tree.points[edge.to].x" :y2="tree.points[edge.to].y" />
        <text class="bit" :x="(tree.points[edge.from].x + tree.points[edge.to].x) / 2 + (edge.label === '0' ? -8 : 8)"
          :y="(tree.points[edge.from].y + tree.points[edge.to].y) / 2 - 1">{{ visitOrder ? (edge.label === '0' ? '左' : '右') : edge.label }}</text>
      </g>
      <g v-for="node in diagram.nodes" :key="node.id" :class="{ lit: lit(tree.points[node.id].path) || visitOrder?.includes(node.id) }"
        :transform="`translate(${tree.points[node.id].x} ${tree.points[node.id].y})`"
        :role="visitOrder ? 'button' : undefined" :tabindex="visitOrder && !disabled ? 0 : undefined"
        :aria-label="visitOrder ? `节点 ${node.label}` : undefined" :aria-pressed="visitOrder ? visitOrder.includes(node.id) : undefined"
        @click="visit(node.id)" @keydown.enter.prevent="visit(node.id)" @keydown.space.prevent="visit(node.id)">
        <circle :r="visitOrder ? 18 : node.label ? 13 : 7" />
        <text y="4">{{ node.label }}</text>
      </g>
    </svg>
    <details>
      <summary>文字版树图</summary>
      <ul>
        <li v-for="edge in diagram.edges" :key="edge.to">
          {{ diagram.nodes.find(node => node.id === edge.from)?.label || '结点 ' + edge.from }}
          的{{ edge.label === '0' ? '左' : '右' }}孩子：
          {{ diagram.nodes.find(node => node.id === edge.to)?.label || '结点 ' + edge.to }}
        </li>
      </ul>
    </details>
  </figure>
</template>

<style scoped>
.learning-tree { margin: 12px 0; padding: 10px; border: 1px solid var(--bg-divider); border-radius: 10px; }
.learning-tree svg { width: 100%; display: block; margin: 0 auto; color: var(--text-primary); }
.learning-tree circle { fill: var(--bg-primary); stroke: currentColor; }
.learning-tree line { stroke: currentColor; stroke-width: 1.6; }
.learning-tree text { fill: currentColor; text-anchor: middle; font-size: 12px; font-weight: 650; }
.learning-tree .bit { paint-order: stroke; stroke: var(--bg-primary); stroke-width: 3px; stroke-linejoin: round; }
.learning-tree .lit { color: var(--color-primary); }
.learning-tree .lit line { stroke-width: 2.5; }
.learning-tree g[role="button"] { cursor: pointer; }
.learning-tree g[role="button"]:focus-visible circle { stroke-width: 3; }
.learning-tree g[aria-pressed="true"] circle { fill: var(--accent-soft); stroke-width: 2; }
.learning-tree .chosen:not(.lit) line { stroke-dasharray: 4 3; stroke-width: 2; }
.learning-tree details { font-size: 12px; }

.learning-tree g { transition: color 240ms; }
.learning-tree .lit circle { transform-box: fill-box; transform-origin: center; animation: confirm 340ms var(--out); }
.learning-tree .lit line { animation: aly-fade-in 300ms; }
</style>
