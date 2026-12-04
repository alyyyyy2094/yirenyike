<script setup lang="ts">
/** 试卷清单：加载/错误/空态与可选中列表；详情和编辑由上层面板承接。 */
import type { PaperListItem } from '@/api/exam'
import { formatUtcDate } from '@/utils/datetime'
import { STATUS_LABEL } from './paperModel'

defineProps<{
  loading: boolean
  errorText: string
  papers: PaperListItem[]
  selectedId: number | null
}>()

const emit = defineEmits<{
  retry: []
  open: [paper: PaperListItem]
  delete: [paper: PaperListItem]
  'go-upload': []
}>()
</script>

<template>
  <div class="paper-list-view">
    <div v-if="loading" class="aly-empty"><span>正在获取试卷清单…</span></div>
    <div v-else-if="errorText" class="error-box">
      <span>{{ errorText }}</span>
      <button class="aly-btn-ghost" @click="emit('retry')">重试</button>
    </div>
    <div v-else-if="!papers.length" class="aly-empty empty-with-action">
      <span>还没有试卷——先传一份往年卷开始急救</span>
      <button class="aly-btn" @click="emit('go-upload')">去上传试卷 →</button>
    </div>

    <div v-else class="paper-list">
      <div
        v-for="paper in papers"
        :key="paper.id"
        class="paper-row"
        :class="{ active: selectedId === paper.id }"
        @click="emit('open', paper)"
      >
        <span class="p-file mono">{{ paper.original_filename }}</span>
        <span
          class="aly-badge"
          :class="{
            'aly-badge-green': paper.status === 'completed',
            'aly-badge-orange': paper.status === 'pending_confirm' || paper.status === 'processing' || paper.status === 'pending',
            'aly-badge-red': paper.status === 'failed',
          }"
        >
          {{ STATUS_LABEL[paper.status] ?? paper.status }}
        </span>
        <span class="p-meta">
          <template v-if="paper.status === 'completed'">{{ paper.question_count }} 题 · 共 {{ paper.total_score ?? '?' }} 分</template>
          <template v-else-if="paper.error">{{ paper.error }}</template>
          <template v-else>{{ formatUtcDate(paper.created_at) }}</template>
        </span>
        <button class="p-del" title="删除试卷" @click.stop="emit('delete', paper)">✕</button>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
.error-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid var(--orange);
  border-radius: var(--radius-md);
  padding: 14px 18px;
  color: var(--text-secondary);
  font-size: 13px;
}

.paper-list {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  overflow: hidden;
}

.paper-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 18px;
  border-bottom: 1px solid var(--bg-divider);
  cursor: pointer;
  font-size: 13px;
  transition: background 0.15s ease;

  &:hover,
  &.active {
    background: var(--accent-soft);
  }

  .p-file {
    flex: 1;
    color: var(--text-primary);
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .p-meta {
    color: var(--text-tertiary);
    font-size: 12px;
    max-width: 260px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .p-del {
    border: none;
    background: transparent;
    color: var(--text-tertiary);
    cursor: pointer;
    font-size: 13px;
    padding: 2px 6px;

    &:hover {
      color: var(--red);
    }
  }
}

.empty-with-action {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}
</style>
