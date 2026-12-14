<script setup lang="ts">
/** 到期项面板：逾期分布、分层筛选、搜索、列表与分段加载。 */
import type { ReviewItem } from '@/api/consolidation'
import {
  reviewItemBadge,
  reviewItemMeta,
  reviewItemTitle,
  type DueFilter,
  type ReviewRating,
} from './model'

const props = defineProps<{
  loading: boolean
  practiceDueTotal: number
  urgentItems: ReviewItem[]
  weekItems: ReviewItem[]
  recentItems: ReviewItem[]
  matchCount: number
  visibleDueItems: ReviewItem[]
  remainingDue: number
  dueFilter: DueFilter
  dueSearch: string
  gradingId: number | null
  focusSet: Set<string>
}>()

const emit = defineEmits<{
  'update:dueSearch': [value: string]
  'set-filter': [kind: DueFilter]
  'open-study': [item: ReviewItem]
  'go-learning-task': [item: ReviewItem]
  'go-practice': [item: ReviewItem]
  grade: [item: ReviewItem, rating: ReviewRating]
  'load-more': []
}>()

function onSearchInput(event: Event) {
  emit('update:dueSearch', (event.target as HTMLInputElement).value)
}

function isFocused(id: number) {
  return props.focusSet.has(String(id))
}
</script>

<template>
  <section class="home-panel due-panel">
    <header class="panel-head">
      <div class="panel-heading">
        <h2 class="panel-title">到期项</h2>
        <p class="panel-sub">逾期越久越靠前</p>
      </div>
      <span class="count-chip mono">{{ practiceDueTotal }}</span>
    </header>

    <!-- 逾期分布：分布条和筛选共用一组计数，避免再放一排重复按钮 -->
    <div v-if="practiceDueTotal && !loading" class="due-visual">
      <div class="visual-head">
        <span class="visual-title">逾期分布</span>
        <span class="visual-sub">共 {{ practiceDueTotal }} 项</span>
      </div>
      <div class="status-distribution" aria-hidden="true">
        <span v-if="urgentItems.length" class="chart-fill chart-high" :style="{ flexGrow: urgentItems.length }" />
        <span v-if="weekItems.length" class="chart-fill chart-medium" :style="{ flexGrow: weekItems.length }" />
        <span v-if="recentItems.length" class="chart-fill chart-low" :style="{ flexGrow: recentItems.length }" />
      </div>
      <div class="visual-foot">
        <div class="filter-chips" role="group" aria-label="按逾期时间筛选">
          <button class="filter-chip chart-high" :class="{ active: !dueSearch && dueFilter === 'urgent' }" type="button" :aria-pressed="!dueSearch && dueFilter === 'urgent'" @click="emit('set-filter', 'urgent')"><i class="chart-key chart-fill chart-high" aria-hidden="true" />30+ 天 <span>{{ urgentItems.length }}</span></button>
          <button class="filter-chip chart-medium" :class="{ active: !dueSearch && dueFilter === 'week' }" type="button" :aria-pressed="!dueSearch && dueFilter === 'week'" @click="emit('set-filter', 'week')"><i class="chart-key chart-fill chart-medium" aria-hidden="true" />7-29 天 <span>{{ weekItems.length }}</span></button>
          <button class="filter-chip chart-low" :class="{ active: !dueSearch && dueFilter === 'recent' }" type="button" :aria-pressed="!dueSearch && dueFilter === 'recent'" @click="emit('set-filter', 'recent')"><i class="chart-key chart-fill chart-low" aria-hidden="true" />0-6 天 <span>{{ recentItems.length }}</span></button>
          <button class="filter-chip" :class="{ active: !dueSearch && dueFilter === 'all' }" type="button" :aria-pressed="!dueSearch && dueFilter === 'all'" @click="emit('set-filter', 'all')">全部 <span>{{ practiceDueTotal }}</span></button>
        </div>
        <div class="toolbar-search">
          <span v-if="dueSearch" class="result-count">找到 {{ matchCount }} 项</span>
          <input class="search-input" type="search" placeholder="搜索题目或知识点" aria-label="搜索复习项" :value="dueSearch" @input="onSearchInput" />
        </div>
      </div>
    </div>

    <div v-if="loading" class="skel-list">
      <div v-for="i in 3" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 8 + '%' }" />
    </div>
    <div v-else-if="!practiceDueTotal" class="aly-empty due-empty">
      <span>今天没有到期的题目复习。做错的题会自动加入队列。</span>
    </div>
    <div v-else-if="!matchCount" class="aly-empty compact-empty">
      <span>{{ dueSearch ? '没有匹配的复习项，换个关键词试试。' : '这组已清空，换个分组继续。' }}</span>
    </div>
    <TransitionGroup v-else tag="ul" name="due" class="due-list">
      <li v-for="it in visibleDueItems" :key="it.id" class="due-row" :class="{ focus: isFocused(it.id) }">
        <span
          class="type-mark"
          :class="it.target_type"
          :title="reviewItemBadge(it)"
          :aria-label="reviewItemBadge(it)"
        >{{ it.target_type === 'question' ? '题' : '知' }}</span>
        <div class="due-main">
          <p class="due-title" :title="reviewItemTitle(it)">{{ reviewItemTitle(it) }}</p>
          <div class="due-meta">
            <span>{{ reviewItemMeta(it) }}</span>
            <span v-if="it.target_type === 'question' && it.kg_node_name" class="task-node">{{ it.kg_node_name }}</span>
            <button class="meta-link" type="button" @click="emit('open-study', it)">先回忆</button>
            <button class="meta-link" type="button" @click="emit('go-learning-task', it)">带入学习</button>
          </div>
        </div>
        <div class="due-actions">
          <div class="grade-group" role="group" aria-label="复习自评">
            <button class="grade-btn forget" type="button" :disabled="gradingId !== null" @click="emit('grade', it, 'forget')">忘了</button>
            <button class="grade-btn hard" type="button" :disabled="gradingId !== null" @click="emit('grade', it, 'hard')">费劲</button>
            <button class="grade-btn good" type="button" :disabled="gradingId !== null" @click="emit('grade', it, 'good')">顺利</button>
          </div>
          <button class="go-btn" type="button" @click="emit('go-practice', it)">
            去做
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
          </button>
        </div>
      </li>
    </TransitionGroup>

    <div v-if="remainingDue" class="load-more">
      <button class="aly-btn-ghost" type="button" @click="emit('load-more')">
        显示更多（剩余 {{ remainingDue }}）
      </button>
    </div>
  </section>
</template>

<style scoped lang="scss">
.home-panel {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 20px;
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.panel-heading {
  min-width: 0;
}

.panel-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
}

.panel-sub {
  margin: 3px 0 0;
  font-size: 10.5px;
  color: var(--text-tertiary);
}

.count-chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 26px;
  height: 24px;
  padding: 0 8px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 700;
}

/* 逾期分布 + 筛选 */
.due-visual {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 10px;
  padding: 12px 14px;
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  background: var(--bg-container);
}

.visual-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.visual-title {
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 700;
}

.visual-sub {
  color: var(--text-tertiary);
  font-size: 12px;
}

.visual-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.filter-chips {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 3px;
}

.filter-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 28px;
  padding: 3px 8px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;

  span { color: var(--text-primary); font-variant-numeric: tabular-nums; }
  &:hover { background: var(--bg-secondary); }
  &.active { border-color: var(--chart-fill, var(--color-primary)); background: var(--bg-secondary); }
}

.toolbar-search {
  display: flex;
  align-items: center;
  gap: 8px;
}

.result-count {
  color: var(--text-tertiary);
  font-size: 9.5px;
  white-space: nowrap;
}

.search-input {
  width: 160px;
  padding: 5px 9px;
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  background: var(--bg-secondary);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 11px;
  outline: none;
  transition: border-color 0.15s ease;

  &::placeholder {
    color: var(--text-tertiary);
  }

  &:focus {
    border-color: var(--accent-border);
  }
}

.load-more {
  display: flex;
  justify-content: center;
  padding: 12px 0 2px;
  border-top: 1px solid var(--bg-divider);
}

.compact-empty {
  padding: 24px 16px;
  border: 0;
}

/* 到期项列表 */
.due-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.due-row {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) auto;
  gap: 12px;
  align-items: center;
  padding: 13px 8px;
  margin: 0 -8px;
  border-radius: 10px;
  border-top: 1px solid var(--bg-divider);
  transition: background 0.15s ease;

  &:first-child {
    border-top: none;
  }

  &:hover {
    background: var(--bg-container);
  }

  &.focus {
    background: var(--accent-soft);
    box-shadow: inset 3px 0 0 var(--color-primary);
  }
}

.type-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  font-size: 11px;
  font-weight: 700;
  flex-shrink: 0;
  background: var(--bg-content);
  color: var(--text-secondary);

  &.question {
    background: var(--accent-soft);
    color: var(--color-primary);
  }
}

.due-main {
  min-width: 0;
}

.due-title {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 0;
  font-size: 12.5px;
  line-height: 1.5;
  font-weight: 600;
  color: var(--text-primary);
}

.due-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  margin-top: 3px;
  font-size: 10px;
  color: var(--text-tertiary);

  .task-node {
    padding: 1px 6px;
    border-radius: 999px;
    background: var(--accent-soft);
    color: var(--color-primary);
    font-size: 9.5px;
    white-space: nowrap;
  }
}

.meta-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 10px;
  text-decoration: underline;
  text-underline-offset: 2px;
  cursor: pointer;

  &:hover {
    color: var(--color-primary);
  }
}

.due-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

/* 评分：三档收进一条轻量分段控件 */
.grade-group {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 9px;
  background: var(--bg-container);
}

.grade-btn {
  padding: 5px 8px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--text-secondary);
  font-family: var(--font-sans);
  font-size: 10.5px;
  font-weight: 600;
  transition: all 0.15s ease;

  &.forget:hover {
    color: var(--orange);
    background: color-mix(in srgb, var(--orange) 12%, transparent);
  }

  &.hard:hover {
    color: var(--text-primary);
    background: var(--bg-secondary);
  }

  &.good:hover {
    color: var(--green);
    background: color-mix(in srgb, var(--green) 12%, transparent);
  }

  &:disabled {
    opacity: 0.45;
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
}

/* 清空态 */
.due-empty {
  position: relative;
  padding: 30px 0;
  border: 0;

  > span {
    position: relative;
    z-index: 1;
  }
}

/* 加载骨架行 */
.skel-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.skel-row {
  height: 46px;
}

@media (max-width: 740px) {
  .home-panel {
    padding: 16px;
    border-radius: 14px;
  }

  .due-visual {
    padding: 10px 12px;
  }

  .visual-foot {
    align-items: flex-start;
  }

  .toolbar-search {
    width: 100%;
  }

  .search-input {
    width: auto;
    flex: 1;
  }

  .due-row {
    grid-template-columns: 30px minmax(0, 1fr);
    gap: 10px;
    align-items: start;
  }

  .due-actions {
    grid-column: 2;
    justify-content: space-between;
    width: 100%;
    margin-top: 2px;
  }
}
.due-list { position: relative; }
.due-move, .due-enter-active, .due-leave-active { transition: transform 280ms var(--out), opacity 160ms; }
.due-enter-from, .due-leave-to { opacity: 0; transform: translateY(8px) scale(.99); }
.due-leave-active { position: absolute; width: 100%; pointer-events: none; }
</style>
