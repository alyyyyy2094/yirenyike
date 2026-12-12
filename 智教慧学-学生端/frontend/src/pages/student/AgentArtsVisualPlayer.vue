<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import GraphDiagram from '@/features/learning-runs/GraphDiagram.vue'
import LearningTree from '@/features/learning-runs/LearningTree.vue'
import type { LearningTreeDiagram } from '@/api/learningRuns'
import type {
  AgentArtsGraphVisual,
  AgentArtsTreeVisual,
  AgentArtsVisual,
} from '@/api/agentarts'
import AgentArtsSequence from './AgentArtsSequence.vue'
import AgentArtsTable from './AgentArtsTable.vue'
import AgentArtsTree from './AgentArtsTree.vue'
import AgentArtsHash from './AgentArtsHash.vue'
import AgentArtsMatrix from './AgentArtsMatrix.vue'

const props = defineProps<{ frames: AgentArtsVisual[] }>()
const index = ref(0)
const playing = ref(false)
let timer: ReturnType<typeof setInterval> | null = null

const current = computed(() => props.frames[Math.min(index.value, props.frames.length - 1)])

watch(() => props.frames, () => {
  index.value = 0
  stop()
}, { deep: false })

function stop() {
  if (timer) clearInterval(timer)
  timer = null
  playing.value = false
}

function togglePlay() {
  if (playing.value) {
    stop()
    return
  }
  if (props.frames.length <= 1) return
  if (index.value >= props.frames.length - 1) index.value = 0
  playing.value = true
  timer = setInterval(() => {
    if (index.value >= props.frames.length - 1) {
      stop()
      return
    }
    index.value += 1
  }, 1100)
}

function previous() {
  stop()
  if (index.value > 0) index.value -= 1
}

function next() {
  stop()
  if (index.value < props.frames.length - 1) index.value += 1
}

function graphOf(visual: AgentArtsGraphVisual) {
  return {
    nodes: visual.nodes,
    directed: visual.directed,
    edges: visual.edges.map(edge => ({
      source: edge.source,
      target: edge.target,
      ...(typeof edge.weight === 'number' ? { weight: edge.weight } : {}),
    })),
  }
}

function treeOf(visual: AgentArtsTreeVisual): LearningTreeDiagram {
  return {
    kind: 'binary_tree',
    root: visual.tree_root,
    nodes: visual.tree_nodes.map(node => ({ id: node.id, label: node.label || '' })),
    edges: visual.tree_edges.map(edge => ({ from: edge.source, to: edge.target, label: edge.label || '' })),
  }
}

onBeforeUnmount(stop)
</script>

<template>
  <figure v-if="current" class="agentarts-player">
    <div class="player-stage">
      <GraphDiagram
        v-if="current.kind === 'graph'"
        :graph="graphOf(current)"
        :active="current.active"
        :label="current.label || '演算图'"
      />
      <LearningTree
        v-else-if="current.kind === 'tree' && !current.multiway"
        :diagram="treeOf(current)"
        :label="current.label || '树图'"
      />
      <AgentArtsTree
        v-else-if="current.kind === 'tree'"
        :visual="current"
      />
      <AgentArtsSequence
        v-else-if="current.kind === 'sequence'"
        :visual="current"
      />
      <AgentArtsTable
        v-else-if="current.kind === 'table'"
        :visual="current"
      />
      <AgentArtsHash
        v-else-if="current.kind === 'hash'"
        :visual="current"
      />
      <AgentArtsMatrix
        v-else-if="current.kind === 'matrix'"
        :visual="current"
      />
    </div>
    <p v-if="current.caption" class="player-caption">{{ current.caption }}</p>
    <div v-if="frames.length > 1" class="player-controls">
      <button type="button" :disabled="index === 0" @click="previous">上一步</button>
      <button type="button" class="play" @click="togglePlay">{{ playing ? '暂停' : '播放' }}</button>
      <button type="button" :disabled="index >= frames.length - 1" @click="next">下一步</button>
      <input
        v-model.number="index"
        type="range"
        min="0"
        :max="frames.length - 1"
        step="1"
        aria-label="演算步骤"
        @input="stop"
      >
      <span class="player-count">第 {{ index + 1 }} / {{ frames.length }} 步</span>
    </div>
  </figure>
</template>

<style scoped>
.agentarts-player {
  margin: 0;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background: var(--bg-container);
  overflow: hidden;
}
.player-stage { overflow-x: auto; }
.player-caption {
  margin: 0;
  padding: 8px 12px;
  border-top: 1px dashed var(--bg-divider);
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.6;
}
.player-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-top: 1px solid var(--bg-divider);
  flex-wrap: wrap;
}
.player-controls button {
  min-height: 27px;
  padding: 0 10px;
  border: 1px solid var(--bg-divider);
  border-radius: 7px;
  background: var(--bg-secondary);
  color: var(--text-secondary);
  cursor: pointer;
  font: inherit;
  font-size: 11px;
}
.player-controls button:hover:not(:disabled) { border-color: var(--accent-border); color: var(--color-primary); }
.player-controls button:disabled { opacity: .4; cursor: not-allowed; }
.player-controls .play {
  border-color: var(--accent-border);
  background: var(--accent-soft);
  color: var(--color-primary);
  font-weight: 650;
}
.player-controls input[type="range"] {
  flex: 1 1 140px;
  min-width: 100px;
  accent-color: var(--color-primary);
}
.player-count {
  color: var(--text-tertiary);
  font-size: 11px;
  white-space: nowrap;
}
</style>
