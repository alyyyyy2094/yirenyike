<script setup lang="ts">
import type { AgentArtsSequenceVisual } from '@/api/agentarts'

const props = defineProps<{ visual: AgentArtsSequenceVisual }>()

function pointerLabels(index: number): string[] {
  return (props.visual.pointers || [])
    .filter(pointer => pointer.index === index)
    .map(pointer => pointer.label)
}
</script>

<template>
  <figure class="agentarts-sequence" :aria-label="visual.label || '序列图'">
    <figcaption v-if="visual.label" class="sequence-label">{{ visual.label }}</figcaption>
    <div class="sequence-row" :class="{ linked: visual.linked }">
      <div
        v-for="(item, index) in visual.items"
        :key="index"
        class="sequence-cell"
        :class="{ active: (visual.active_indexes || []).includes(index), empty: item === '' }"
      >
        <span v-if="pointerLabels(index).length" class="sequence-pointers">
          {{ pointerLabels(index).join(' / ') }}
        </span>
        <span class="sequence-value">{{ item === '' ? '∅' : item }}</span>
        <span class="sequence-index">{{ index }}</span>
      </div>
      <span v-if="visual.linked" class="sequence-null">→ NULL</span>
    </div>
    <p v-if="visual.caption" class="sequence-caption">{{ visual.caption }}</p>
  </figure>
</template>

<style scoped>
.agentarts-sequence {
  margin: 10px 0 0;
  padding: 12px 10px 8px;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background: var(--bg-primary);
  overflow-x: auto;
}
.sequence-label {
  margin: 0 0 10px;
  color: var(--text-tertiary);
  font-size: 11px;
  font-weight: 750;
  letter-spacing: .06em;
}
.sequence-row {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  min-width: max-content;
  padding: 14px 2px 4px;
}
.sequence-cell {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-width: 48px;
  height: 54px;
  padding: 4px 6px;
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  background: var(--bg-secondary);
}
.sequence-cell.empty { opacity: .55; }
.sequence-cell.active {
  border-color: var(--accent-border);
  background: var(--accent-soft);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--color-primary) 14%, transparent);
}
.sequence-value {
  color: var(--text-primary);
  font-size: 14px;
  font-weight: 700;
  line-height: 1.2;
}
.sequence-index {
  margin-top: 3px;
  color: var(--text-tertiary);
  font-size: 10px;
}
.sequence-pointers {
  position: absolute;
  bottom: calc(100% + 4px);
  left: 50%;
  transform: translateX(-50%);
  color: var(--color-primary);
  font-size: 10px;
  font-weight: 750;
  white-space: nowrap;
}
.sequence-row.linked .sequence-cell + .sequence-cell::before {
  content: '→';
  position: absolute;
  right: calc(100% + 2px);
  color: var(--text-tertiary);
  font-size: 13px;
}
.sequence-null {
  align-self: center;
  color: var(--text-tertiary);
  font-size: 11px;
  white-space: nowrap;
}
.sequence-caption {
  margin: 8px 0 0;
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.6;
}
</style>
