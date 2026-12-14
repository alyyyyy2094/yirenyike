<script setup lang="ts">
/** 卡点分组列表：集中度、搜索、未解决过滤、重做/带入目标/解决/删除。 */
import type { StuckPointItem } from '@/api/consolidation'
import { formatStuckDate, SOURCE_LABEL, type StuckGroup } from './model'

defineProps<{
  loading: boolean
  onlyOpen: boolean
  search: string
  groups: StuckGroup[]
  visibleGroups: StuckGroup[]
  concentratedGroups: StuckGroup[]
  maxGroupSize: number
  remainingGroups: number
  focusedId: number | null
}>()

const emit = defineEmits<{
  'update:search': [value: string]
  'load-more': []
  redo: [item: StuckPointItem]
  resolve: [item: StuckPointItem]
  remove: [item: StuckPointItem]
  plan: [item: StuckPointItem]
}>()

function onSearchInput(event: Event) {
  emit('update:search', (event.target as HTMLInputElement).value)
}
</script>

<template>
  <section class="home-panel stuck-panel">
    <div v-if="!loading" class="stuck-toolbar">
      <span class="toolbar-summary">{{ onlyOpen ? '未解决' : '全部' }} · {{ groups.length }} 个知识点</span>
      <div class="toolbar-search">
        <span v-if="search" class="result-count">找到 {{ groups.length }} 个</span>
        <input class="search-input" type="search" placeholder="搜索知识点或描述" aria-label="搜索卡点" :value="search" @input="onSearchInput" />
      </div>
    </div>

    <div v-if="loading" class="skel-list">
      <div v-for="i in 3" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 8 + '%' }" />
    </div>

    <div v-else-if="groups.length === 0" class="aly-empty stuck-empty">
      <span>{{ search ? '没有匹配的卡点，换个关键词试试。' : (onlyOpen ? '没有未解决的卡点——对话中暴露困惑后，这里会出现重做清单。' : '还没有卡点记录。') }}</span>
    </div>

    <div v-else class="stuck-groups stagger">
      <!-- 有同一知识点多条卡点时才显示集中度；没有集中问题就保持简洁 -->
      <div v-if="concentratedGroups.length" class="stuck-visual">
        <div class="visual-head">
          <span class="visual-title">卡点集中度</span>
          <span class="visual-sub">同一知识点 ≥2 条</span>
        </div>
        <div class="concentrated-list">
          <button
            v-for="group in concentratedGroups.slice(0, 5)"
            :key="`conc-${group.key}`"
            class="concentrated-row"
            type="button"
            :title="`查看「${group.node}」的卡点`"
            @click="emit('update:search', group.node)"
          >
            <span class="concentrated-name">{{ group.node }}</span>
            <span class="concentrated-track" aria-hidden="true"><span :style="{ width: (group.items.length / maxGroupSize) * 100 + '%' }" /></span>
            <span class="concentrated-count mono">{{ group.items.length }}</span>
          </button>
        </div>
      </div>

      <section v-for="group in visibleGroups" :key="group.key" class="stuck-group">
        <header class="group-head">
          <div class="group-title">
            <span class="group-dot" aria-hidden="true" />
            <span>{{ group.node }}</span>
          </div>
          <span class="group-count mono">{{ group.items.length }} 条</span>
        </header>

        <article
          v-for="item in group.items"
          :id="`stuck-${item.id}`"
          :key="item.id"
          class="stuck-row"
          :class="{ resolved: item.status === 'resolved', 'source-focus': item.id === focusedId }"
        >
          <div class="stuck-body">
            <div class="stuck-meta">
              <span class="source-badge" :class="item.source === 'chat' ? 'is-chat' : 'is-other'">
                {{ SOURCE_LABEL[item.source] ?? item.source }}
              </span>
              <span v-if="item.status === 'resolved'" class="status-badge">已解决</span>
              <span class="stuck-date mono">{{ formatStuckDate(item.created_at) }}</span>
            </div>
            <p class="stuck-desc">{{ item.description }}</p>
            <p v-if="item.evidence" class="stuck-evidence" :title="item.evidence">{{ item.evidence }}</p>
          </div>

          <div class="stuck-actions">
            <button class="go-btn" type="button" @click="emit('redo', item)">
              去重做
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
            </button>
            <div class="icon-actions">
              <button
                v-if="item.status === 'open'"
                class="icon-btn"
                type="button"
                title="带入学习目标"
                aria-label="带入学习目标"
                @click="emit('plan', item)"
              >
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3h7v7M21 3l-9 9M10 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
              </button>
              <button
                v-if="item.status === 'open'"
                class="icon-btn"
                type="button"
                title="标记解决"
                aria-label="标记解决"
                @click="emit('resolve', item)"
              >
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 6 9 17l-5-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>
              </button>
              <button
                class="icon-btn danger"
                type="button"
                title="删除"
                aria-label="删除卡点"
                @click="emit('remove', item)"
              >
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 15a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" /></svg>
              </button>
            </div>
          </div>
        </article>
      </section>
    </div>

    <div v-if="remainingGroups" class="load-more">
      <button class="aly-btn-ghost" type="button" @click="emit('load-more')">
        显示更多知识点（剩余 {{ remainingGroups }}）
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

.stuck-panel {
  padding: 20px;
}

.stuck-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--bg-divider);
}

.toolbar-summary {
  color: var(--text-secondary);
  font-size: 11px;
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
  width: 180px;
  padding: 6px 10px;
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  background: var(--bg-container);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 11px;
  outline: none;

  &:focus {
    border-color: var(--accent-border);
  }
}

.stuck-visual {
  margin-top: 12px;
  padding: 12px 14px;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background: var(--bg-container);
}

.visual-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}

.visual-title {
  color: var(--text-primary);
  font-size: 12px;
  font-weight: 700;
}

.visual-sub {
  color: var(--text-tertiary);
  font-size: 10px;
}

.concentrated-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 18px;
}

.concentrated-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 90px 24px;
  align-items: center;
  gap: 8px;
  padding: 4px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: pointer;

  &:hover {
    background: var(--bg-secondary);
  }
}

.concentrated-name {
  overflow: hidden;
  color: var(--text-secondary);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.concentrated-track {
  height: 7px;
  border-radius: 999px;
  background: var(--bg-divider);
  overflow: hidden;

  span {
    display: block;
    height: 100%;
    border-radius: 999px;
    background: var(--color-primary);
  }
}

.concentrated-count {
  color: var(--text-primary);
  font-size: 10.5px;
  font-weight: 700;
  text-align: right;
}

.stuck-group {
  margin-top: 14px;
}

.group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px dashed var(--bg-divider);
}

.group-title {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-primary);
  font-size: 12px;
  font-weight: 700;
}

.group-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: var(--color-primary);
}

.group-count {
  color: var(--text-tertiary);
  font-size: 10px;
}

.stuck-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 16px;
  align-items: center;
  padding: 12px 2px;
  border-bottom: 1px solid var(--bg-divider);

  &.resolved {
    opacity: 0.55;
  }

  &.source-focus {
    background: var(--accent-soft);
    box-shadow: inset 3px 0 0 var(--color-primary);
  }
}

.stuck-body {
  min-width: 0;
}

.stuck-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  margin-bottom: 4px;
}

.source-badge {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-tertiary);
  font-size: 9px;

  &.is-chat {
    background: var(--accent-soft);
    color: var(--color-primary);
  }
}

.status-badge {
  padding: 1px 6px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--green) 12%, transparent);
  color: var(--green);
  font-size: 9px;
}

.stuck-date {
  color: var(--text-tertiary);
  font-size: 9px;
}

.stuck-desc {
  margin: 0;
  color: var(--text-primary);
  font-size: 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.stuck-evidence {
  margin: 3px 0 0;
  color: var(--text-tertiary);
  font-size: 10.5px;
  line-height: 1.5;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stuck-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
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

.icon-actions {
  display: flex;
  align-items: center;
  gap: 4px;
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

.stuck-empty {
  padding: 30px 0;
  border: 0;
}

.skel-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 12px;
}

.skel-row {
  height: 46px;
}

.load-more {
  display: flex;
  justify-content: center;
  padding: 12px 0 2px;
}

@media (max-width: 900px) {
  .concentrated-list {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 740px) {
  .home-panel {
    padding: 16px;
    border-radius: 14px;
  }

  .stuck-panel {
    padding: 16px;
  }

  .toolbar-search {
    width: 100%;
  }

  .search-input {
    width: auto;
    flex: 1;
  }

  .stuck-row {
    grid-template-columns: 1fr;
    gap: 8px;
    align-items: start;
  }

  .stuck-actions {
    justify-content: space-between;
    width: 100%;
  }
}

.concentrated-track > span { transform-origin: left; animation: unfold 480ms var(--out); }
.status-badge { animation: settle var(--motion-base) var(--spring); }
.stuck-desc { line-height: 1.75; max-width: 46em; }
</style>
