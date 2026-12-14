<script setup lang="ts">
/**
 * 结构操作画布 —— 序列槽位模型可视化 + 树遍历点选。
 * 栈：纵向列、栈顶在上；队列：横向行、front/rear 下方标注；
 * 链表：横向节点 + 箭头连接（head 隐含首位，尾部 NULL）；
 * 树遍历：静态树按序点选（interactive 时节点可点，pickedValues 标访问序号徽标）。
 * 状态每次整体替换（applyStep 纯函数产物），diff 槽位让刚变化的格子闪烁一次。
 */
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import type { OperationState } from '@/api/operation'
import { placeTree, treeEdges, type TreePlacement } from '@/utils/operationMachine'

const props = withDefaults(defineProps<{
  state: OperationState
  interactive?: boolean
  pickedValues?: string[]
}>(), {
  interactive: false,
  pickedValues: () => [],
})

const emit = defineEmits<{ (e: 'pick', value: string): void }>()

const topIdx = computed(() => (props.state.type === 'stack' ? props.state.top ?? -1 : -1))
const frontIdx = computed(() => (props.state.type === 'queue' ? props.state.front ?? 0 : -1))
const rearIdx = computed(() => (props.state.type === 'queue' ? props.state.rear ?? 0 : -1))

/** 栈从栈顶往下渲染（slots 尾部是栈顶） */
const stackCells = computed(() => {
  if (props.state.type !== 'stack') return []
  return (props.state.slots ?? [])
    .map((value, idx) => ({ idx, value }))
    .slice()
    .reverse()
})

const queueCells = computed(() => {
  if (props.state.type !== 'queue') return []
  return (props.state.slots ?? []).map((value, idx) => ({ idx, value }))
})

const listCells = computed(() => {
  if (props.state.type !== 'linked_list') return []
  return (props.state.slots ?? []).map((value, idx) => ({ idx, value }))
})

const queueFull = computed(() => props.state.type === 'queue' && rearIdx.value >= (props.state.slots ?? []).length)
const stackEmpty = computed(() => props.state.type === 'stack' && topIdx.value < 0)

// ---------- 树布局（≤7 节点：中序位为横坐标、深度为纵坐标） ----------
const COL_W = 74
const DEPTH_H = 64
const NODE_R = 22

const treeNodes = computed<TreePlacement[]>(() =>
  props.state.type === 'tree_traversal' && props.state.tree ? placeTree(props.state.tree as never) : [])
const treeLinks = computed(() =>
  props.state.type === 'tree_traversal' && props.state.tree ? treeEdges(props.state.tree as never) : [])
const treeWidth = computed(() => Math.max(1, ...treeNodes.value.map((n) => n.col + 1)) * COL_W)
const treeHeight = computed(() => Math.max(1, ...treeNodes.value.map((n) => n.depth + 1)) * DEPTH_H)

function nodePos(n: TreePlacement) {
  return { cx: n.col * COL_W + COL_W / 2, cy: n.depth * DEPTH_H + NODE_R + 10 }
}

const visitOrder = computed(() => {
  const map = new Map<string, number>()
  props.pickedValues.forEach((v, i) => {
    if (!map.has(v)) map.set(v, i + 1) // 错步回退时保留首次序号
  })
  return map
})

function onPick(value: string) {
  if (props.interactive) emit('pick', value)
}

// 变化格闪烁：对比前后 slots 找到刚被写入/清空的槽位
const flashIdx = ref<number | null>(null)
let flashTimer: number | undefined
watch(() => props.state, (nv, ov) => {
  if (!nv || !ov) return
  const slots = nv.slots
  const old = ov.slots
  if (!slots || !old) return
  const idx = slots.findIndex((v, i) => v !== old[i])
  if (idx >= 0) {
    flashIdx.value = idx
    window.clearTimeout(flashTimer)
    flashTimer = window.setTimeout(() => { flashIdx.value = null }, 700)
  }
})
onBeforeUnmount(() => window.clearTimeout(flashTimer))
</script>

<template>
  <div class="op-canvas" :class="`t-${state.type}`">
    <!-- 栈：纵向 -->
    <div v-if="state.type === 'stack'" class="stack-area">
      <span v-if="stackEmpty" class="empty-flag">空栈</span>
      <div class="stack-col">
        <div v-for="cell in stackCells" :key="cell.idx" class="stack-row">
          <span class="ptr" :class="{ active: cell.idx === topIdx }">{{ cell.idx === topIdx ? '▶ top' : '' }}</span>
          <div
            class="cell"
            :class="{ filled: !!cell.value, empty: !cell.value, flash: cell.idx === flashIdx }"
          >{{ cell.value ?? '' }}</div>
        </div>
        <div class="base-line"></div>
      </div>
    </div>

    <!-- 队列：横向 -->
    <div v-else-if="state.type === 'queue'" class="queue-area">
      <div class="queue-row">
        <div v-for="cell in queueCells" :key="cell.idx" class="queue-cell-wrap">
          <div
            class="cell"
            :class="{ filled: !!cell.value, empty: !cell.value, flash: cell.idx === flashIdx }"
          >{{ cell.value ?? '' }}</div>
          <span class="ptr-below" :class="{ active: cell.idx === frontIdx || cell.idx === rearIdx }">
            <template v-if="cell.idx === frontIdx && cell.idx === rearIdx">front·rear</template>
            <template v-else-if="cell.idx === frontIdx">front</template>
            <template v-else-if="cell.idx === rearIdx">rear</template>
          </span>
        </div>
        <span v-if="queueFull" class="rear-flag">rear（已满）</span>
      </div>
    </div>

    <!-- 链表：横向节点 + 箭头 -->
    <div v-else-if="state.type === 'linked_list'" class="list-area">
      <span class="head-flag">head ▶</span>
      <template v-if="listCells.length">
        <template v-for="(cell, i) in listCells" :key="cell.idx">
          <div class="cell" :class="{ filled: !!cell.value, flash: cell.idx === flashIdx }">{{ cell.value ?? '' }}</div>
          <span class="list-arrow">→</span>
        </template>
      </template>
      <span class="null-flag">NULL</span>
    </div>

    <!-- 树遍历：静态树 + 按序点选 -->
    <div v-else-if="state.type === 'tree_traversal'" class="tree-area" :style="{ width: `${treeWidth}px`, height: `${treeHeight}px` }">
      <svg class="tree-edges" :width="treeWidth" :height="treeHeight">
        <line
          v-for="(e, i) in treeLinks"
          :key="i"
          :x1="nodePos(e.from).cx" :y1="nodePos(e.from).cy"
          :x2="nodePos(e.to).cx" :y2="nodePos(e.to).cy"
          stroke="var(--bg-divider)" stroke-width="2"
        />
      </svg>
      <button
        v-for="n in treeNodes"
        :key="n.value"
        class="tree-node"
        :class="{ picked: visitOrder.has(n.value) }"
        :style="{ left: `${nodePos(n).cx - NODE_R}px`, top: `${nodePos(n).cy - NODE_R}px`, width: `${NODE_R * 2}px`, height: `${NODE_R * 2}px` }"
        :disabled="!interactive || visitOrder.has(n.value)"
        @click="onPick(n.value)"
      >{{ n.value }}
        <span v-if="visitOrder.has(n.value)" class="visit-badge">{{ visitOrder.get(n.value) }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped lang="scss">
.op-canvas {
  display: flex;
  justify-content: center;
  align-items: center;
  padding: 22px 12px;
  background: var(--bg-content);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  min-height: 200px;
}

.cell {
  width: 48px;
  height: 48px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 17px;
  font-weight: 700;
  font-family: var(--font-mono, monospace);
  border-radius: var(--radius-sm);
  box-sizing: border-box;
  transition: background 0.25s ease, border-color 0.25s ease;

  &.filled {
    background: var(--accent-soft);
    color: var(--color-primary);
    border: 1.5px solid var(--accent-border);
  }

  &.empty {
    background: transparent;
    border: 1.5px dashed var(--bg-divider);
    color: var(--text-tertiary);
  }

  &.flash {
    animation: cell-flash 0.7s ease;
  }
}

@keyframes cell-flash {
  0% { transform: scale(1); box-shadow: 0 0 0 0 rgba(120, 170, 255, 0); }
  35% { transform: scale(1.12); box-shadow: 0 0 14px 2px var(--accent-soft); }
  100% { transform: scale(1); box-shadow: 0 0 0 0 rgba(120, 170, 255, 0); }
}

// 栈
.stack-area {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.stack-col { display: flex; flex-direction: column; }

.stack-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.ptr {
  width: 58px;
  font-size: 12px;
  font-family: var(--font-mono, monospace);
  color: var(--text-tertiary);
  text-align: right;

  &.active { color: var(--color-primary); font-weight: 700; }
}

.base-line {
  margin-left: 68px;
  width: 48px;
  height: 3px;
  background: var(--bg-divider);
  border-radius: 2px;
}

.empty-flag {
  font-size: 12px;
  color: var(--text-tertiary);
}

// 队列
.queue-area { display: flex; justify-content: center; }

.queue-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.queue-cell-wrap {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}

.ptr-below {
  height: 16px;
  font-size: 11px;
  font-family: var(--font-mono, monospace);
  color: var(--text-tertiary);

  &.active { color: var(--color-primary); font-weight: 700; }
}

.rear-flag {
  align-self: center;
  margin-left: 4px;
  font-size: 11px;
  color: var(--text-tertiary);
  white-space: nowrap;
}

// 链表
.list-area {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  justify-content: center;
}

.head-flag {
  font-size: 12px;
  font-family: var(--font-mono, monospace);
  color: var(--color-primary);
  font-weight: 700;
  margin-right: 2px;
}

.list-arrow {
  color: var(--text-tertiary);
  font-size: 16px;
}

.null-flag {
  font-size: 12px;
  font-family: var(--font-mono, monospace);
  color: var(--text-tertiary);
}

// 树
.tree-area { position: relative; }

.tree-edges {
  position: absolute;
  inset: 0;
}

.tree-node {
  position: absolute;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  border: 1.5px solid var(--accent-border);
  background: var(--bg-secondary);
  color: var(--text-primary);
  font-size: 15px;
  font-weight: 700;
  font-family: var(--font-mono, monospace);
  cursor: pointer;
  transition: all 0.15s ease;

  &:hover:not(:disabled) {
    background: var(--accent-soft);
    transform: scale(1.08);
  }

  &.picked {
    background: var(--accent-soft);
    color: var(--color-primary);
    border-color: var(--color-primary);
    cursor: default;
  }

  &:disabled:not(.picked) {
    cursor: default;
    opacity: 0.9;
  }

  .visit-badge {
    position: absolute;
    top: -7px;
    right: -7px;
    width: 17px;
    height: 17px;
    border-radius: 50%;
    background: var(--color-primary);
    color: var(--bg-secondary);
    font-size: 10px;
    display: flex;
    align-items: center;
    justify-content: center;
  }
}

.stack-col .cell.filled, .queue-row .cell.filled, .list-area .cell.filled {
  animation: insert-cell 320ms var(--spring);
  &.flash { animation: insert-cell 320ms var(--spring), cell-flash 480ms ease; }
}
.stack-col { --entry-x: 0px; --entry-y: -20px; }
.queue-row { --entry-x: 20px; --entry-y: 0px; }
.list-area { --entry-x: 0px; --entry-y: 12px; }
@keyframes insert-cell {
  from { opacity: 0; translate: var(--entry-x) var(--entry-y); }
}
.visit-badge { animation: confirm 300ms var(--out); }
.list-arrow { animation: aly-fade-in 320ms; }
</style>
