<script setup lang="ts">
import { computed } from 'vue'
import type { AgentArtsTreeVisual } from '@/api/agentarts'

const props = defineProps<{ visual: AgentArtsTreeVisual }>()

interface Point {
  x: number
  y: number
  width: number
}

function nodeWidth(label: string) {
  return Math.max(44, Math.min(140, label.length * 11 + 20))
}

const layout = computed(() => {
  const labels = new Map(props.visual.tree_nodes.map(node => [node.id, node.label || '∅']))
  const children = new Map<string, string[]>()
  for (const edge of props.visual.tree_edges) {
    const rows = children.get(edge.source) ?? []
    rows.push(edge.target)
    children.set(edge.source, rows)
  }
  const points = new Map<string, Point>()
  let leaves = 0
  let depthMax = 0
  const walk = (id: string, depth: number): number => {
    depthMax = Math.max(depthMax, depth)
    const kids = children.get(id) ?? []
    let x: number
    if (!kids.length) {
      x = 26 + leaves++ * 88
    } else {
      const values = kids.map(child => walk(child, depth + 1))
      x = (values[0] + values[values.length - 1]) / 2
    }
    points.set(id, { x, y: 28 + depth * 82, width: nodeWidth(labels.get(id) || '∅') })
    return x
  }
  walk(props.visual.tree_root, 0)
  return {
    points,
    labels,
    width: Math.max(140, leaves * 88 + 30),
    height: (depthMax + 1) * 82 + 30,
  }
})
</script>

<template>
  <figure class="agentarts-tree" :aria-label="visual.label || '树图'">
    <figcaption v-if="visual.label" class="tree-label">{{ visual.label }}</figcaption>
    <svg
      :viewBox="`0 0 ${layout.width} ${layout.height}`"
      :style="{ maxWidth: layout.width + 'px' }"
      role="img"
      :aria-label="visual.label || '多叉树'"
    >
      <g v-for="(edge, index) in visual.tree_edges" :key="index">
        <line
          v-if="layout.points.get(edge.source) && layout.points.get(edge.target)"
          :x1="layout.points.get(edge.source)!.x"
          :y1="layout.points.get(edge.source)!.y + 15"
          :x2="layout.points.get(edge.target)!.x"
          :y2="layout.points.get(edge.target)!.y - 15"
        />
      </g>
      <g
        v-for="node in visual.tree_nodes"
        :key="node.id"
        :transform="`translate(${layout.points.get(node.id)?.x ?? 0} ${layout.points.get(node.id)?.y ?? 0})`"
      >
        <rect
          :x="-(layout.points.get(node.id)?.width ?? 44) / 2"
          y="-15"
          :width="layout.points.get(node.id)?.width ?? 44"
          height="30"
          rx="7"
        />
        <text y="4">{{ layout.labels.get(node.id) || '∅' }}</text>
      </g>
    </svg>
    <p v-if="visual.caption" class="tree-caption">{{ visual.caption }}</p>
  </figure>
</template>

<style scoped>
.agentarts-tree {
  margin: 0;
  padding: 10px 8px 6px;
  overflow-x: auto;
}
.tree-label {
  margin: 0 0 8px;
  color: var(--text-tertiary);
  font-size: 11px;
  font-weight: 750;
  letter-spacing: .06em;
}
.agentarts-tree svg {
  width: 100%;
  display: block;
  margin: 0 auto;
  color: var(--text-primary);
}
.agentarts-tree line {
  stroke: var(--text-tertiary);
  stroke-width: 1.5;
}
.agentarts-tree rect {
  fill: var(--bg-secondary);
  stroke: var(--text-secondary);
  stroke-width: 1.3;
}
.agentarts-tree text {
  fill: var(--text-primary);
  text-anchor: middle;
  font-size: 12px;
  font-weight: 700;
}
.tree-caption {
  margin: 8px 0 0;
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.6;
}
</style>
