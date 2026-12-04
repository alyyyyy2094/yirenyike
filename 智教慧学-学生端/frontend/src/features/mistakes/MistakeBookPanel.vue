<script setup lang="ts">
/** 共性本：确认落库的知识点×题型条目，可标记解决或移除。 */
import type { MistakePatternEntry } from '@/api/mistakes'
import { stateTypeLabel } from '@/utils/stateDetails'
import { formatRecordedAt } from './model'

defineProps<{
  loading: boolean
  items: MistakePatternEntry[]
}>()

const emit = defineEmits<{
  toggle: [entry: MistakePatternEntry]
  remove: [entry: MistakePatternEntry]
}>()
</script>

<template>
  <div class="tab-body">
  <div v-if="loading" class="skel-list">
    <div v-for="i in 3" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 8 + '%' }" />
  </div>
  <div v-else-if="!items.length" class="aly-empty">
    <span>还没有记录的共性条目——在「薄弱知识点」里生成 AI 归纳后，点「记入共性本」。</span>
  </div>
  <ul v-else class="pattern-list">
    <li
      v-for="entry in items"
      :key="entry.id"
      class="pattern-row book-row"
      :class="{ 'is-resolved': entry.status === 'resolved' }"
    >
      <div class="row-main">
        <div class="row-title-line">
          <span class="p-node">{{ entry.kg_node_name ?? '未关联知识点' }}</span>
          <span v-if="entry.question_type" class="type-badge">{{ stateTypeLabel(entry.question_type) }}</span>
          <span class="status-chip" :class="{ resolved: entry.status === 'resolved' }">
            {{ entry.status === 'resolved' ? '已解决' : '进行中' }}
          </span>
        </div>
        <div class="row-meta">
          <span class="recorded">记于 {{ formatRecordedAt(entry.created_at) }}</span>
        </div>
        <div class="book-insight">
          <p><span class="book-label">误区</span>{{ entry.description }}</p>
          <p v-if="entry.suggestion"><span class="book-label suggestion">建议</span>{{ entry.suggestion }}</p>
        </div>
      </div>

      <div class="row-actions">
        <button class="meta-link" type="button" @click="emit('toggle', entry)">
          {{ entry.status === 'resolved' ? '重新打开' : '标记解决' }}
        </button>
        <button class="icon-btn danger" type="button" title="移除共性条目" aria-label="移除共性条目" @click="emit('remove', entry)">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 15a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" /></svg>
        </button>
      </div>
    </li>
  </ul>
  </div>
</template>

<style scoped lang="scss">
.skel-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 0;
}

.skel-row {
  height: 46px;
}

.pattern-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.pattern-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 16px;
  align-items: center;
  padding: 14px 2px;
  border-top: 1px solid var(--bg-divider);
  transition: opacity 0.15s ease;

  &:first-child {
    border-top: none;
  }

  &.is-resolved {
    opacity: 0.55;
  }
}

.row-main {
  min-width: 0;
}

.row-title-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.p-node {
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}

.type-badge {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-tertiary);
  font-size: 9.5px;
  white-space: nowrap;
}

.status-chip {
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-size: 9.5px;
  font-weight: 700;
  white-space: nowrap;

  &.resolved {
    background: color-mix(in srgb, var(--green) 12%, transparent);
    color: var(--green);
  }
}

.row-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 3px;
  font-size: 10px;
  color: var(--text-tertiary);
}

.recorded {
  color: var(--text-tertiary);
}

.row-actions {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-shrink: 0;
}

.meta-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 10.5px;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  transition: color 0.15s ease;

  &:hover {
    color: var(--color-primary);
    text-decoration: underline;
    text-underline-offset: 2px;
  }

  &:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
}

.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  color: var(--text-tertiary);
  transition: all 0.15s ease;

  svg {
    width: 14px;
    height: 14px;
  }

  &:hover {
    background: var(--bg-container);
    border-color: var(--bg-divider);
  }

  &.danger:hover {
    color: var(--red);
    border-color: var(--red);
  }
}

.book-insight {
  display: flex;
  flex-direction: column;
  gap: 3px;
  margin-top: 6px;

  p {
    margin: 0;
    font-size: 11.5px;
    line-height: 1.6;
    color: var(--text-secondary);
  }
}

.book-label {
  display: inline-block;
  margin-right: 6px;
  color: var(--color-primary);
  font-size: 9.5px;
  font-weight: 700;

  &.suggestion {
    color: var(--green);
  }
}

@media (max-width: 740px) {
  .pattern-row {
    grid-template-columns: 1fr;
    gap: 8px;
    align-items: start;
    padding: 14px 2px;
  }

  .row-actions {
    justify-content: space-between;
    width: 100%;
  }
}
</style>
