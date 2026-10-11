<script setup lang="ts">
/**
 * 结构操作画布 —— 序列槽位模型可视化（纯展示，不含交互逻辑）。
 * 栈：纵向列、栈顶在上，left 侧标注 top 指针；队列：横向行，下方标注 front/rear。
 * 状态每次整体替换（applyStep 纯函数产物），diff 槽位让刚变化的格子闪烁一次。
 */
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import type { OperationState } from '@/api/operation'

const props = defineProps<{ state: OperationState }>()

const topIdx = computed(() => (props.state.type === 'stack' ? props.state.top ?? -1 : -1))
const frontIdx = computed(() => (props.state.type === 'queue' ? props.state.front ?? 0 : -1))
const rearIdx = computed(() => (props.state.type === 'queue' ? props.state.rear ?? 0 : -1))

/** 栈从栈顶往下渲染（slots 尾部是栈顶） */
const stackCells = computed(() => {
  if (props.state.type !== 'stack') return []
  return props.state.slots
    .map((value, idx) => ({ idx, value }))
    .slice()
    .reverse()
})

const queueCells = computed(() => {
  if (props.state.type !== 'queue') return []
  return props.state.slots.map((value, idx) => ({ idx, value }))
})

const queueFull = computed(() => props.state.type === 'queue' && rearIdx.value >= props.state.slots.length)
const stackEmpty = computed(() => props.state.type === 'stack' && topIdx.value < 0)

// 变化格闪烁：对比前后 slots 找到刚被写入/清空的槽位
const flashIdx = ref<number | null>(null)
let flashTimer: number | undefined
watch(() => props.state, (nv, ov) => {
  if (!nv || !ov) return
  const idx = nv.slots.findIndex((v, i) => v !== ov.slots[i])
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
    <div v-else class="queue-area">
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
  </div>
</template>

<style scoped lang="scss">
.op-canvas {
  display: flex;
  justify-content: center;
  padding: 22px 12px;
  background: var(--bg-content);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  min-height: 200px;
  align-items: center;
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

.stack-col {
  display: flex;
  flex-direction: column;
}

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

  &.active {
    color: var(--color-primary);
    font-weight: 700;
  }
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
.queue-area {
  display: flex;
  justify-content: center;
}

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

  &.active {
    color: var(--color-primary);
    font-weight: 700;
  }
}

.rear-flag {
  align-self: center;
  margin-left: 4px;
  font-size: 11px;
  color: var(--text-tertiary);
  white-space: nowrap;
}
</style>
