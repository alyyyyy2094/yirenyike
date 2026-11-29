<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { GitBranch, Link2, MousePointer2, Plus, Trash2 } from 'lucide-vue-next'
import { learningExamplesApi, type VisualSpec } from '@/api/learningExamples'
import StructureCanvasSurface from './StructureCanvasSurface.vue'
import type { CanvasLink, CanvasNode, ChildSide } from './structureCanvas'

const props = defineProps<{ kind: 'graph' | 'tree'; disabled?: boolean; comparing?: boolean }>()
const emit = defineEmits<{ submit: [payload: { spec: VisualSpec; mode: 'practice' | 'demo' }] }>()
const tree = props.kind === 'tree'
const limit = tree ? 8 : 6
const algorithms = tree ? [
  ['tree_traversal', '先序 / 中序 / 后序'],
  ['tree_inorder', '中序逐步栈'],
] : [
  ['bfs', 'BFS 广度优先搜索'],
  ['dfs', 'DFS 深度优先搜索'],
  ['prim', 'Prim 最小生成树'],
  ['topological', '拓扑排序'],
  ['critical_path', '关键路径'],
  ['shortest_path', '最短路径'],
]
const algorithm = ref(algorithms[0][0])
const nodes = ref<CanvasNode[]>([])
const links = ref<CanvasLink[]>([])
let nextLinkId = 0
const origin = ref('')
const target = ref('')
const graphDirected = ref(false)
const mode = ref<'select' | 'edge' | ChildSide>('select')
const source = ref('')
const selectedNode = ref('')
const selectedLink = ref<number | null>(null)
const error = ref('')
const validating = ref(false)
let validation = 0
watch(() => props.disabled, (disabled) => {
  if (disabled) {
    validation += 1
    validating.value = false
  }
})

const locked = computed(() => Boolean(props.disabled || validating.value))
const weighted = computed(() => ['prim', 'critical_path', 'shortest_path'].includes(algorithm.value))
const directedOnly = computed(() => tree || ['topological', 'critical_path'].includes(algorithm.value))
const canChooseDirection = computed(() => ['dfs', 'shortest_path'].includes(algorithm.value))
const directed = computed(() => directedOnly.value || (canChooseDirection.value && graphDirected.value))
const needsOrigin = computed(() => !['topological', 'critical_path'].includes(algorithm.value))
const originCandidates = computed(() => tree ? nodes.value.filter(node =>
  !links.value.some(link => link.target === node.id)) : nodes.value)
const activeLink = computed(() => links.value.find(link => link.id === selectedLink.value))
const hint = computed(() => {
  if (mode.value === 'select') return '拖动节点摆放位置，点选节点或线进行编辑。'
  const relation = mode.value === 'left' ? '左孩子' : '右孩子'
  if (tree) return source.value ? `已选父节点 ${source.value}，再点它的${relation}。` : `先点父节点，再点${relation}。`
  return source.value ? `已选 ${source.value}，再点边的另一端。` : '依次点选边的两个端点。'
})

function setMode(next: typeof mode.value) {
  mode.value = next
  clearSelection()
}

function clearSelection() {
  selectedNode.value = ''
  selectedLink.value = null
  source.value = ''
  error.value = ''
}

function moveNode(id: string, x: number, y: number) {
  const node = nodes.value.find(node => node.id === id)
  if (node) Object.assign(node, { x, y })
}

function addNode() {
  const id = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'.split('').find(id => !nodes.value.some(node => node.id === id))
  if (!id || nodes.value.length >= limit) return
  const spots = [
    [0.5, 0.2], [0.25, 0.5], [0.75, 0.5], [0.12, 0.8], [0.38, 0.8],
    [0.62, 0.8], [0.88, 0.8], [0.15, 0.15], [0.85, 0.15],
  ]
  const distance = ([x, y]: number[]) => Math.min(...nodes.value.map(node => Math.hypot(x - node.x, y - node.y)))
  const [x, y] = nodes.value.length ? spots.sort((a, b) => distance(b) - distance(a))[0] : spots[0]
  nodes.value.push({ id, x, y })
  if (!origin.value) origin.value = id
  setMode('select')
  selectedNode.value = id
}

function addLink(from: string, to: string, side?: ChildSide, weight = 1) {
  links.value.push({ id: ++nextLinkId, source: from, target: to, side, weight })
}

function loadGraph(spec: VisualSpec) {
  if (tree || spec.kind !== 'graph' || spec.algorithm !== 'bfs') return
  algorithm.value = 'bfs'
  const edges = (spec.edges ?? []).map(edge => Array.isArray(edge) ? edge : [edge.source, edge.target])
  const ids = spec.nodes ?? [...new Set(edges.flat())]
  nodes.value = ids.map((id, index) => {
    const angle = 2 * Math.PI * index / ids.length - Math.PI / 2
    return { id, x: 0.5 + 0.33 * Math.cos(angle), y: 0.5 + 0.35 * Math.sin(angle) }
  })
  links.value = []
  for (const [a, b] of edges) if (a && b) addLink(a, b)
  origin.value = spec.start ?? ids[0] ?? ''
  graphDirected.value = spec.directed === true
  selectedNode.value = ''
  selectedLink.value = null
  error.value = ''
  setMode('select')
}

defineExpose({ loadGraph })

function loadExample() {
  if (nodes.value.length) return
  nodes.value = (tree ? [
    { id: 'A', x: 0.5, y: 0.13 }, { id: 'B', x: 0.26, y: 0.49 },
    { id: 'C', x: 0.74, y: 0.49 }, { id: 'D', x: 0.13, y: 0.86 },
  ] : [
    { id: 'A', x: 0.16, y: 0.5 }, { id: 'B', x: 0.46, y: 0.15 },
    { id: 'C', x: 0.46, y: 0.85 }, { id: 'D', x: 0.84, y: 0.5 },
  ])
  origin.value = 'A'
  if (tree) {
    addLink('A', 'B', 'left')
    addLink('A', 'C', 'right')
    addLink('B', 'D', 'left')
  } else {
    addLink('A', 'B', undefined, 2)
    addLink('A', 'C', undefined, 5)
    addLink('B', 'C')
    addLink('C', 'D', undefined, 3)
  }
  setMode('select')
}

function selectNode(id: string) {
  if (locked.value) return
  error.value = ''
  selectedLink.value = null
  if (mode.value === 'select') {
    selectedNode.value = id
    return
  }
  if (!source.value || source.value === id) {
    source.value = source.value ? '' : id
    return
  }
  const from = source.value
  if (mode.value === 'left' || mode.value === 'right') {
    if (id === origin.value || links.value.some(link => link.target === id)) {
      error.value = id === origin.value ? '根节点不能作为孩子。' : '这个节点已有父节点，请先删掉原来的连线。'
      return
    }
    if (links.value.some(link => link.source === from && link.side === mode.value)) {
      error.value = '这个位置已有孩子，请先删掉原来的连线。'
      return
    }
    let ancestor: string | undefined = from
    while (ancestor) {
      if (ancestor === id) {
        error.value = '这条连线会让树出现环。'
        return
      }
      ancestor = links.value.find(link => link.target === ancestor)?.source
    }
    addLink(from, id, mode.value)
  } else {
    if (links.value.some(link => link.source === from && link.target === id ||
        !directed.value && link.source === id && link.target === from)) {
      error.value = '这两个节点间已有同样的边。'
      return
    }
    if (links.value.length >= 12) {
      error.value = '图最多支持 12 条边。'
      return
    }
    addLink(from, id)
  }
  source.value = ''
}

function selectLink(id: number) {
  if (locked.value) return
  setMode('select')
  selectedLink.value = id
}

function renameNode(event: Event) {
  const input = event.target as HTMLInputElement
  const id = input.value.trim().toUpperCase()
  const previous = selectedNode.value
  if (id === previous) {
    input.value = previous
    return
  }
  if (!/^[A-Z\u3400-\u9fff]$/.test(id) || nodes.value.some(node => node.id === id)) {
    input.value = previous
    error.value = '节点名称须是未使用的单个字母或汉字。'
    return
  }
  const node = nodes.value.find(node => node.id === previous)
  if (!node) return
  node.id = id
  for (const link of links.value) {
    if (link.source === previous) link.source = id
    if (link.target === previous) link.target = id
  }
  if (origin.value === previous) origin.value = id
  if (target.value === previous) target.value = id
  selectedNode.value = id
  error.value = ''
}

function removeSelection() {
  const id = selectedNode.value
  if (id) nodes.value = nodes.value.filter(node => node.id !== id)
  links.value = links.value.filter(link => link.id !== selectedLink.value && link.source !== id && link.target !== id)
  if (origin.value === id) origin.value = originCandidates.value[0]?.id ?? ''
  if (target.value === id) target.value = ''
  clearSelection()
}

function buildSpec(): VisualSpec | undefined {
  if (!nodes.value.length) {
    error.value = '请先添加节点。'
    return
  }
  const layout = { editor: `${props.kind}-canvas` }
  if (tree) {
    if (links.value.length !== nodes.value.length - 1) {
      error.value = '请把所有节点连到同一棵树上。'
      return
    }
    const children = Object.fromEntries(nodes.value.map(({ id }) => [id, { left: null, right: null }])) as
      NonNullable<VisualSpec['children']>
    for (const { source, target, side } of links.value) {
      if (side) children[source][side] = target
    }
    return { kind: 'tree', algorithm: algorithm.value, root: origin.value, children, layout }
  }
  if (!links.value.length) {
    error.value = '请先连接一条边。'
    return
  }
  if (!directed.value && links.value.some(link => links.value.some(other =>
    link.source === other.target && link.target === other.source))) {
    error.value = '切换到无向图后，请删除重复的边。'
    return
  }
  if (weighted.value && links.value.some(link => !Number.isInteger(link.weight) || link.weight < 1 || link.weight > 99)) {
    error.value = '边的权值须为 1 到 99 的整数。'
    return
  }
  return {
    kind: 'graph', algorithm: algorithm.value, nodes: nodes.value.map(node => node.id),
    directed: directed.value, start: needsOrigin.value ? origin.value : null, layout,
    ...(algorithm.value === 'shortest_path' && { target: target.value || null }),
    ...(weighted.value
      ? { weighted_edges: links.value.map(({ source, target, weight }) => [source, target, weight]) }
      : { edges: links.value.map(({ source, target }) => [source, target]) }),
  }
}

async function submit(submitMode: 'practice' | 'demo') {
  if (locked.value) return
  error.value = ''
  const spec = buildSpec()
  if (!spec) return
  const expected = ++validation
  validating.value = true
  try {
    const result = await learningExamplesApi.validate(spec)
    if (expected !== validation || props.disabled) return
    if (result.ok) emit('submit', { spec, mode: submitMode })
    else error.value = result.errors.join('；') || '画布数据不完整'
  } catch (cause) {
    if (expected === validation) error.value = cause instanceof Error ? cause.message : '校验失败'
  } finally {
    if (expected === validation) validating.value = false
  }
}
</script>

<template>
  <section class="structure-canvas" :aria-label="tree ? '二叉树编辑器' : '图编辑器'">
    <div class="canvas-settings">
      <label><span>算法</span>
        <select v-model="algorithm" :disabled="locked" @change="clearSelection">
          <option v-for="[value, name] in algorithms" :key="value" :value="value">{{ name }}</option>
        </select>
      </label>
      <label v-if="needsOrigin"><span>{{ tree ? '根节点' : '起点' }}</span>
        <select v-model="origin" :disabled="locked || !nodes.length">
          <option v-if="!nodes.length" value="">—</option>
          <option v-for="{ id } in originCandidates" :key="id">{{ id }}</option>
        </select>
      </label>
      <label v-if="algorithm === 'shortest_path'"><span>终点</span>
        <select v-model="target" :disabled="locked || !nodes.length">
          <option value="">不限</option>
          <option v-for="{ id } in nodes" :key="id">{{ id }}</option>
        </select>
      </label>
      <label v-if="canChooseDirection" class="direction-choice">
        <input v-model="graphDirected" type="checkbox" :disabled="locked" @change="clearSelection">有向图
      </label>
      <span v-else-if="!tree" class="canvas-muted">{{ directed ? '有向图' : '无向图' }}</span>
      <span class="canvas-count canvas-muted">{{ nodes.length }} / {{ limit }} 节点</span>
    </div>
    <div class="canvas-tools" role="group" aria-label="绘图工具">
      <button type="button" :aria-pressed="mode === 'select'" :disabled="locked" @click="setMode('select')">
        <MousePointer2 :size="14" aria-hidden="true" /> 选择／拖动
      </button>
      <button type="button" :disabled="locked || nodes.length >= limit" @click="addNode">
        <Plus :size="14" aria-hidden="true" /> 添加节点
      </button>
      <template v-if="tree">
        <button type="button" :aria-pressed="mode === 'left'" :disabled="locked || nodes.length < 2" @click="setMode('left')">
          <GitBranch :size="14" aria-hidden="true" /> 连左孩子
        </button>
        <button type="button" :aria-pressed="mode === 'right'" :disabled="locked || nodes.length < 2" @click="setMode('right')">
          <GitBranch :size="14" aria-hidden="true" /> 连右孩子
        </button>
      </template>
      <button v-else type="button" :aria-pressed="mode === 'edge'" :disabled="locked || nodes.length < 2" @click="setMode('edge')">
        <Link2 :size="14" aria-hidden="true" /> 连边
      </button>
      <button v-if="!nodes.length" type="button" :disabled="locked" @click="loadExample">载入示例</button>
    </div>
    <p class="canvas-hint canvas-muted" role="status">{{ hint }}</p>
    <StructureCanvasSurface :nodes="nodes" :links="links" :directed="directed" :weighted="weighted"
      :anchor="needsOrigin ? origin : ''" :anchor-label="tree ? '根' : '起'"
      :goal="algorithm === 'shortest_path' ? target : ''"
      :selected-node="selectedNode" :selected-link="selectedLink" :source="source" :disabled="locked"
      @move="moveNode" @select-node="selectNode" @select-link="selectLink" @clear="clearSelection" />
    <div v-if="selectedNode || activeLink" class="canvas-inspector">
      <label v-if="selectedNode">节点名称 <input :value="selectedNode" maxlength="1" :disabled="locked"
        @change="renameNode" @keydown.enter.prevent="($event.target as HTMLInputElement).blur()"></label>
      <template v-else-if="activeLink">
        <strong>{{ activeLink.source }} {{ directed ? '→' : '—' }} {{ activeLink.target }}</strong>
        <label v-if="weighted">权值 <input v-model.number="activeLink.weight" type="number"
          min="1" max="99" step="1" :disabled="locked"></label>
      </template>
      <button type="button" :disabled="locked" @click="removeSelection">
        <Trash2 :size="14" aria-hidden="true" /> {{ selectedNode ? '删除节点' : '删除连线' }}
      </button>
    </div>
    <p v-if="error" class="canvas-error" role="alert">{{ error }}</p>
    <div class="canvas-actions">
      <span v-if="validating" class="canvas-muted" role="status">正在校验…</span>
      <button v-if="algorithm === 'bfs' && !comparing" type="button" :disabled="locked || !nodes.length" @click="submit('practice')">校验并出题</button>
      <button type="button" class="canvas-primary" :disabled="locked || !nodes.length" @click="submit('demo')">{{ comparing ? '预测变化' : '校验并演示' }}</button>
    </div>
  </section>
</template>

<style scoped>
.structure-canvas { display: grid; gap: 10px; font-size: 13px; }
.canvas-settings, .canvas-tools, .canvas-inspector, .canvas-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.canvas-settings label, .canvas-inspector label { display: inline-flex; align-items: center; gap: 5px; }
.canvas-settings .direction-choice { white-space: nowrap; }
.canvas-muted, .canvas-settings label { color: var(--text-secondary); }
.canvas-count { margin-inline-start: auto; white-space: nowrap; }
.canvas-hint, .canvas-error { margin: 0; }
.canvas-error { color: var(--red); }
.canvas-inspector input { width: 60px; }
.structure-canvas button, .structure-canvas select, .canvas-inspector input {
  border: 1px solid var(--bg-divider);
  border-radius: 7px;
  background: var(--bg-content);
  color: var(--text-primary);
  font: inherit;
  padding: 6px 8px;
}
.canvas-tools button, .canvas-inspector button { display: inline-flex; align-items: center; gap: 5px; }
.structure-canvas button:not(:disabled) { cursor: pointer; }
.structure-canvas button:disabled, .structure-canvas select:disabled { opacity: .48; }
.canvas-actions { justify-content: flex-end; }
.canvas-actions button { padding-inline: 11px; }
.canvas-tools button[aria-pressed="true"], .canvas-actions .canvas-primary {
  border-color: var(--accent-border);
  background: var(--accent-soft);
  color: var(--color-primary);
}
</style>
