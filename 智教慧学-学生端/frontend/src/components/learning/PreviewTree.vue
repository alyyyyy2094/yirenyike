<script setup lang="ts">
import type { TreeNode } from '@/features/learning-preview/model'
const props = defineProps<{ nodes: TreeNode[] }>()
function parentOf(node: TreeNode) { return props.nodes.find(parent => parent.label === node.parent) }
</script>

<template>
  <svg class="preview-tree" viewBox="0 0 360 205" role="img" aria-label="二叉树结构示意图">
    <template v-for="node in nodes" :key="`edge-${node.label}`">
      <line v-if="parentOf(node)" :x1="parentOf(node)!.x" :y1="parentOf(node)!.y + 15"
        :x2="node.x" :y2="node.y - 15" />
    </template>
    <g v-for="node in nodes" :key="node.label">
      <circle :cx="node.x" :cy="node.y" r="20" :class="{ root: !node.parent }" />
      <text :x="node.x" :y="node.y + 1" text-anchor="middle" dominant-baseline="middle">{{ node.label }}</text>
    </g>
  </svg>
</template>

<style scoped>
.preview-tree { display: block; width: 100%; max-width: 390px; margin: 4px auto; overflow: visible; }
line { stroke: var(--bg-divider); stroke-width: 2; }
circle { fill: var(--bg-secondary); stroke: var(--bg-divider); stroke-width: 1.8; }
circle.root { fill: var(--accent-soft); stroke: var(--accent-border); }
text { fill: var(--text-primary); font: 600 15px var(--font-code); }
</style>
