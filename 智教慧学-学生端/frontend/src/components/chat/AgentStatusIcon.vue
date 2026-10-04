<template>
  <span class="status-icon" :class="status" :aria-label="statusLabel" role="img">
    <span v-if="status === 'running'" class="spinner" />
    <span v-else-if="status === 'success'">✓</span>
    <span v-else-if="status === 'failed'">!</span>
    <span v-else-if="status === 'cancelled'">■</span>
    <span v-else>·</span>
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { AgentStepStatus } from '@/types/agent'

const props = defineProps<{ status: AgentStepStatus }>()

const statusLabel = computed(() => ({
  pending: '等待执行',
  running: '正在执行',
  success: '执行成功',
  failed: '执行失败',
  cancelled: '已取消',
}[props.status]))
</script>

<style scoped>
.status-icon {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 700;
  background: var(--bg-content);
  color: var(--text-tertiary);
  border: 1px solid var(--bg-divider);
}
.status-icon.running { color: var(--color-primary); border-color: var(--accent-border); background: var(--accent-soft); }
.status-icon.success { color: var(--green); border-color: var(--green); background: transparent; }
.status-icon.failed { color: var(--red); border-color: var(--red); background: transparent; }
.status-icon.cancelled { color: var(--text-tertiary); border-color: var(--bg-divider); background: var(--bg-content); }
.spinner {
  width: 10px;
  height: 10px;
  border: 2px solid var(--bg-divider);
  border-top-color: var(--color-primary);
  border-radius: 50%;
  animation: agent-spin 0.8s linear infinite;
}
@keyframes agent-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) {
  .spinner { animation: none; border-color: var(--color-primary); }
}
</style>
