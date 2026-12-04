<script setup lang="ts">
/** 操作日志：逐步动作与错误原因，逆序展示最近一步。 */
import { describeAction } from '@/utils/operationMachine'
import type { OperationLogEntry } from './model'

defineProps<{
  log: OperationLogEntry[]
  isTree: boolean
}>()
</script>

<template>
  <aside class="log-card aly-card">
    <h3 class="log-title">操作日志</h3>
    <p v-if="!log.length" class="log-empty">还没有操作——{{ isTree ? '按遍历序点击节点' : '从下方按钮开始' }}</p>
    <ol v-else class="log-list">
      <li v-for="(entry, index) in log" :key="log.length - index" class="log-item" :class="{ bad: !entry.ok }">
        <span class="log-flag">{{ entry.ok ? '✓' : '✗' }}</span>
        <span class="mono">{{ describeAction(entry.action) }}</span>
        <span v-if="entry.error" class="log-err">{{ entry.error }}</span>
      </li>
    </ol>
  </aside>
</template>

<style scoped lang="scss">
.aly-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 18px;
}

.log-card {
  .log-title {
    margin: 0 0 10px;
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .log-empty {
    margin: 0;
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.log-list {
  margin: 0;
  padding: 0;
  list-style: none;
  max-height: 420px;
  overflow-y: auto;
}

.log-item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--bg-divider);
  font-size: 12px;
  color: var(--text-primary);
  flex-wrap: wrap;

  .log-flag {
    color: var(--green);
    font-weight: 700;
  }

  &.bad .log-flag { color: var(--red); }

  .log-err {
    width: 100%;
    color: var(--red);
    font-size: 11px;
  }
}
</style>
