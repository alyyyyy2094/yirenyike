<script setup lang="ts">
/** 错题集中度排行、严重度分布和筛选/搜索。 */
import type { MistakePattern } from '@/api/mistakes'
import {
  barWidth, maxWrongCount, severityClass, type MistakeFilter,
} from './model'

const props = defineProps<{
  items: MistakePattern[]
  highItems: MistakePattern[]
  mediumItems: MistakePattern[]
  lowItems: MistakePattern[]
  chartItems: MistakePattern[]
  matchCount: number
  filter: MistakeFilter
  search: string
}>()

const emit = defineEmits<{
  'set-filter': [filter: MistakeFilter]
  'update:search': [value: string]
  'focus-node': [name: string | null]
}>()

function onSearchInput(event: Event) {
  emit('update:search', (event.target as HTMLInputElement).value)
}

function widthOf(count: number) {
  return barWidth(count, maxWrongCount(props.items))
}
</script>

<template>
  <div v-if="items.length" class="pattern-visual">
    <div class="rank-block">
      <div class="visual-head">
        <span class="visual-title">错题集中度</span>
        <span class="visual-sub">优先处理这 {{ chartItems.length }} 个</span>
      </div>
      <div class="rank-list">
        <button
          v-for="(pattern, index) in chartItems"
          :key="`chart-${pattern.course_id}-${pattern.kg_id}-${pattern.node_name ?? 'none'}`"
          class="rank-row"
          type="button"
          :title="`查看「${pattern.node_name ?? '未关联知识点'}」`"
          @click="emit('focus-node', pattern.node_name)"
        >
          <span class="rank-index mono">{{ index + 1 }}</span>
          <span class="rank-name">{{ pattern.node_name ?? '未关联知识点' }}</span>
          <span class="rank-track" aria-hidden="true">
            <span class="rank-fill chart-fill" :class="'chart-' + severityClass(pattern.wrong_question_count)" :style="{ width: widthOf(pattern.wrong_question_count) }" />
          </span>
          <span class="rank-value mono">{{ pattern.wrong_question_count }}</span>
        </button>
      </div>
    </div>

    <div class="dist-block">
      <div class="visual-head">
        <span class="visual-title">严重度分布</span>
        <span class="visual-sub">{{ items.length }} 个知识点</span>
      </div>
      <div class="status-distribution" aria-hidden="true">
        <span v-if="highItems.length" class="chart-fill chart-high" :style="{ flexGrow: highItems.length }" />
        <span v-if="mediumItems.length" class="chart-fill chart-medium" :style="{ flexGrow: mediumItems.length }" />
        <span v-if="lowItems.length" class="chart-fill chart-low" :style="{ flexGrow: lowItems.length }" />
      </div>
      <div class="dist-legend" role="group" aria-label="严重度图例和筛选">
        <button class="dist-item chart-high" type="button" :aria-pressed="!search && filter === 'high'" title="错 3 道及以上" @click="emit('set-filter', 'high')"><i class="chart-key chart-fill chart-high" aria-hidden="true" />重点 <b>{{ highItems.length }}</b></button>
        <button class="dist-item chart-medium" type="button" :aria-pressed="!search && filter === 'medium'" title="错 2 道" @click="emit('set-filter', 'medium')"><i class="chart-key chart-fill chart-medium" aria-hidden="true" />需关注 <b>{{ mediumItems.length }}</b></button>
        <button class="dist-item chart-low" type="button" :aria-pressed="!search && filter === 'low'" title="错 1 道" @click="emit('set-filter', 'low')"><i class="chart-key chart-fill chart-low" aria-hidden="true" />单次 <b>{{ lowItems.length }}</b></button>
      </div>
      <p class="dist-note">单次错误 {{ lowItems.length }} 个，已收起；先从重点和需关注开始。</p>
    </div>
  </div>

  <!-- 筛选与搜索：默认只看重点，长尾按需展开 -->
  <div v-if="items.length" class="pattern-toolbar">
    <div class="filter-chips" role="group" aria-label="按严重度筛选">
      <button class="filter-chip" :class="{ active: !search && filter === 'high' }" type="button" :aria-pressed="!search && filter === 'high'" @click="emit('set-filter', 'high')">重点 <span>{{ highItems.length }}</span></button>
      <button class="filter-chip" :class="{ active: !search && filter === 'medium' }" type="button" :aria-pressed="!search && filter === 'medium'" @click="emit('set-filter', 'medium')">需关注 <span>{{ mediumItems.length }}</span></button>
      <button class="filter-chip" :class="{ active: !search && filter === 'low' }" type="button" :aria-pressed="!search && filter === 'low'" @click="emit('set-filter', 'low')">单次 <span>{{ lowItems.length }}</span></button>
      <button class="filter-chip" :class="{ active: !search && filter === 'all' }" type="button" :aria-pressed="!search && filter === 'all'" @click="emit('set-filter', 'all')">全部 <span>{{ items.length }}</span></button>
    </div>
    <div class="toolbar-search">
      <span v-if="search" class="result-count">找到 {{ matchCount }} 个</span>
      <input class="search-input" type="search" placeholder="搜索知识点" aria-label="搜索知识点" :value="search" @input="onSearchInput" />
    </div>
  </div>
</template>

<style scoped lang="scss">
/* ========== 整体可视化：集中度排行 + 严重度分布 ========== */
.pattern-visual {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(280px, 1fr);
  gap: 24px;
  margin: 12px 0 14px;
  padding: 14px 16px;
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  background: var(--bg-container);
}

.rank-block,
.dist-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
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
  white-space: nowrap;
}

.rank-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.rank-row {
  display: grid;
  grid-template-columns: 18px minmax(90px, 1.3fr) minmax(60px, 2fr) 22px;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 4px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s ease;

  &:hover {
    background: var(--bg-secondary);
  }
}

.rank-index {
  color: var(--text-tertiary);
  font-size: 9px;
  text-align: right;
}

.rank-name {
  overflow: hidden;
  color: var(--text-secondary);
  font-size: 10.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rank-track {
  height: 8px;
  border-radius: 999px;
  background: var(--bg-divider);
  overflow: hidden;
}

.rank-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
}

.rank-value {
  color: var(--text-primary);
  font-size: 11px;
  font-weight: 700;
  text-align: right;
}

.dist-block {
  justify-content: center;
}

.dist-legend {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 12px;
}

.dist-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 28px;
  padding: 2px 6px;
  border: 1px solid transparent;
  border-radius: 5px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;

  b { color: var(--text-primary); font-variant-numeric: tabular-nums; }
  &:hover { background: var(--bg-secondary); }
  &[aria-pressed='true'] { border-color: var(--chart-fill); background: var(--bg-secondary); }
}

.dist-note {
  margin: 0;
  color: var(--text-tertiary);
  font-size: 9.5px;
  line-height: 1.5;
}

/* ========== 筛选与搜索 ========== */
.pattern-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 0 8px;
  border-bottom: 1px solid var(--bg-divider);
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
  gap: 4px;
  padding: 4px 9px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 10.5px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;

  span {
    opacity: 0.8;
    font-family: var(--font-code);
    font-size: 9px;
  }

  &:hover {
    color: var(--text-primary);
    background: var(--bg-container);
  }

  &.active {
    color: var(--color-primary);
    background: var(--accent-soft);
  }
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
  background: var(--bg-container);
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

@media (max-width: 900px) {
  .pattern-visual {
    grid-template-columns: 1fr;
    gap: 16px;
  }
}

@media (max-width: 740px) {
  .pattern-visual {
    padding: 12px;
  }

  .rank-row {
    grid-template-columns: 18px minmax(0, 1.55fr) minmax(40px, 1fr) 20px;
    gap: 6px;
  }

  .rank-name {
    font-size: 10px;
  }

  .pattern-toolbar {
    align-items: flex-start;
  }

  .toolbar-search {
    width: 100%;
  }

  .search-input {
    width: auto;
    flex: 1;
  }
}
.rank-fill { transform-origin: left; animation: unfold 520ms var(--out); }
</style>
