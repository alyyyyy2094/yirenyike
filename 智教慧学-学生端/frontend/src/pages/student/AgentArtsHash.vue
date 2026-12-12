<script setup lang="ts">
import type { AgentArtsHashVisual } from '@/api/agentarts'

defineProps<{ visual: AgentArtsHashVisual }>()
</script>

<template>
  <figure class="agentarts-hash" :aria-label="visual.label || '散列表'">
    <figcaption v-if="visual.label" class="hash-label">{{ visual.label }}</figcaption>
    <div class="hash-rows">
      <div
        v-for="(bucket, index) in visual.buckets"
        :key="index"
        class="hash-row"
        :class="{ active: visual.active_index === index }"
      >
        <span class="hash-index">{{ index }}</span>
        <span class="hash-arrow">→</span>
        <span v-if="bucket.length === 0" class="hash-empty">空</span>
        <template v-else>
          <span v-for="(key, keyIndex) in bucket" :key="keyIndex" class="hash-key">
            {{ key }}
            <span v-if="keyIndex < bucket.length - 1" class="hash-link">→</span>
          </span>
        </template>
      </div>
    </div>
    <p v-if="visual.caption" class="hash-caption">{{ visual.caption }}</p>
  </figure>
</template>

<style scoped>
.agentarts-hash {
  margin: 0;
  padding: 12px 10px 8px;
  overflow-x: auto;
}
.hash-label {
  margin: 0 0 10px;
  color: var(--text-tertiary);
  font-size: 11px;
  font-weight: 750;
  letter-spacing: .06em;
}
.hash-rows {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: max-content;
}
.hash-row {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 4px 7px;
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  background: var(--bg-secondary);
}
.hash-row.active {
  border-color: var(--accent-border);
  background: var(--accent-soft);
}
.hash-index {
  display: inline-flex;
  width: 26px;
  height: 26px;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  background: var(--bg-container);
  color: var(--text-tertiary);
  font-size: 11px;
  font-weight: 700;
}
.hash-arrow { color: var(--text-tertiary); font-size: 12px; }
.hash-empty { color: var(--text-tertiary); font-size: 11px; }
.hash-key {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 26px;
  padding: 0 8px;
  border: 1px solid var(--bg-divider);
  border-radius: 6px;
  background: var(--bg-primary);
  color: var(--text-primary);
  font-size: 12px;
  font-weight: 700;
}
.hash-link { color: var(--text-tertiary); font-size: 11px; }
.hash-caption {
  margin: 9px 0 0;
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.6;
}
</style>
