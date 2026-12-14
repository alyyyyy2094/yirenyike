<script setup lang="ts">
import { STUDENT_EVIDENCE } from '@/router/paths'
/** 薄弱知识点列表：严重度徽标、AI 行内参考、记入共性本与再练一组。 */
import type { MistakeInsightItem, MistakePattern, MistakePatternEntry } from '@/api/mistakes'
import {
  formatRecordedAt, bookHasPattern, insightFor, patternKey, severityClass, typeChips,
} from './model'

defineProps<{
  visibleItems: MistakePattern[]
  totalItems: number
  matchCount: number
  remaining: number
  search: string
  focusNodes: Set<string>
  insights: Map<string, MistakeInsightItem>
  bookItems: MistakePatternEntry[]
  savingKey: string
  insightNote: string
}>()

const emit = defineEmits<{
  confirm: [pattern: MistakePattern]
  practice: [pattern: MistakePattern]
  'load-more': []
}>()
</script>

<template>
  <p v-if="insightNote" class="inline-note">{{ insightNote }}</p>
  <p v-else-if="insights.size" class="inline-note">AI 已归纳 {{ insights.size }} 条，结果附在下方对应知识点中。</p>

  <div v-if="!totalItems" class="aly-empty">
    <span>当前没有错题，继续保持！原始作答可在「题目练习 → 做题记录」中按学科查看。</span>
  </div>
  <div v-else-if="!matchCount" class="aly-empty compact-empty">
    <span>{{ search ? '没有匹配的知识点，换个关键词试试。' : '当前筛选下没有知识点，试试「需关注」或「全部」。' }}</span>
  </div>

  <ul v-else class="pattern-list stagger">
    <li
      v-for="pattern in visibleItems"
      :key="`${pattern.course_id}-${pattern.kg_id}-${pattern.node_name ?? 'none'}`"
      class="pattern-row"
      :class="{ focus: focusNodes.has(pattern.node_name ?? '') }"
    >
      <div class="row-main" :title="pattern.summary">
        <div class="row-title-line">
          <span class="p-node">{{ pattern.node_name ?? '未关联知识点' }}</span>
          <span class="wrong-count" :class="severityClass(pattern.wrong_question_count)">{{ pattern.wrong_question_count }} 道</span>
        </div>
        <div class="row-meta">
          <span class="type-line">{{ typeChips(pattern) }}</span>
          <span v-if="formatRecordedAt(pattern.last_recorded_at)" class="recorded">
            最近 {{ formatRecordedAt(pattern.last_recorded_at) }}
          </span>
        </div>
      </div>

      <div class="row-actions">
        <RouterLink
          v-if="pattern.course_id && pattern.node_name"
          class="meta-link"
          :to="{ path: STUDENT_EVIDENCE, query: { course_id: pattern.course_id, topic: pattern.node_name } }"
        >查看知识点</RouterLink>
        <button
          class="go-btn"
          type="button"
          :disabled="!pattern.node_name"
          :title="pattern.node_name ? '按该知识点进刷题流（未做优先 + 错题重现）' : '未关联知识点，无抽题范围'"
          @click="emit('practice', pattern)"
        >
          再练一组
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
        </button>
      </div>

      <div v-if="insightFor(pattern, insights)" class="insight-box">
        <div class="insight-head">
          <span class="insight-tag">AI 参考</span>
          <button
            class="meta-link"
            type="button"
            :disabled="savingKey === patternKey(pattern)"
            title="把这条共性记入共性本，之后对话会针对性纠正（软证据，不计入掌握度）"
            @click="emit('confirm', pattern)"
          >
            {{ savingKey === patternKey(pattern) ? '记入中…' : (bookHasPattern(pattern, bookItems) ? '更新共性本' : '记入共性本') }}
          </button>
        </div>
        <p class="insight-line"><span class="insight-label">误区</span>{{ insightFor(pattern, insights)!.mistake }}</p>
        <p v-if="insightFor(pattern, insights)!.suggestion" class="insight-line">
          <span class="insight-label suggestion">建议</span>{{ insightFor(pattern, insights)!.suggestion }}
        </p>
      </div>
    </li>
  </ul>

  <div v-if="remaining" class="load-more">
    <button class="aly-btn-ghost" type="button" @click="emit('load-more')">
      显示更多（剩余 {{ remaining }}）
    </button>
  </div>

  <p class="panel-footnote">原始错题可在「题目练习 → 做题记录」中按学科查看；AI 归纳仅供参考，不计入掌握度。</p>
</template>

<style scoped lang="scss">
.inline-note {
  margin: 10px 0 0;
  font-size: 10.5px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.compact-empty {
  padding: 24px 16px;
  border: 0;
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

  &.focus {
    background: var(--accent-soft);
    box-shadow: inset 3px 0 0 var(--color-primary);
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

.wrong-count {
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-size: 10px;
  font-weight: 700;
  white-space: nowrap;

  &.medium {
    background: color-mix(in srgb, var(--orange) 12%, transparent);
    color: var(--orange);
  }

  &.low {
    background: var(--bg-content);
    color: var(--text-tertiary);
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

.type-line {
  color: var(--text-secondary);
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

.go-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 5px 0;
  border: 0;
  background: transparent;
  color: var(--color-primary);
  font-family: var(--font-sans);
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
  cursor: pointer;

  svg {
    width: 13px;
    height: 13px;
    transition: transform 0.15s ease;
  }

  &:hover svg {
    transform: translateX(2px);
  }

  &:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }
}

/* AI 归纳：作为行内参考块，而不是第二层卡片 */
.insight-box {
  grid-column: 1 / -1;
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-top: 2px;
  padding: 10px 12px;
  border-left: 2px solid var(--accent-border);
  border-radius: 0 8px 8px 0;
  background: color-mix(in srgb, var(--accent-soft) 65%, transparent);
}

.insight-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.insight-tag {
  color: var(--color-primary);
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.04em;
}

.insight-line {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.insight-label {
  display: inline-block;
  margin-right: 6px;
  color: var(--color-primary);
  font-size: 9.5px;
  font-weight: 700;

  &.suggestion {
    color: var(--green);
  }
}

.load-more {
  display: flex;
  justify-content: center;
  padding: 12px 0 2px;
  border-top: 1px solid var(--bg-divider);
}

.panel-footnote {
  margin: 10px 0 2px;
  font-size: 10px;
  line-height: 1.6;
  color: var(--text-tertiary);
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
.insight-box { animation: rise 230ms var(--out); line-height: 1.75; }
</style>
