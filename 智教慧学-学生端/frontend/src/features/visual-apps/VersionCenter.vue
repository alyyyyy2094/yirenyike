<script setup lang="ts">
import { computed } from 'vue'
import type { Kind } from './api'
import {
  itemKey, sameSource, versionTags,
  type ListSnapshot, type VersionSummary,
} from './versionCenter'

const props = defineProps<{
  state: ListSnapshot
  source: { kind: Kind; id: string }
  viewing: Record<string, number>
  busy: string[]
  restoring: string
}>()

const emit = defineEmits<{
  (e: 'open', item: VersionSummary): void
  (e: 'favorite', item: VersionSummary): void
  (e: 'restore', item: VersionSummary): void
  (e: 'retry'): void
  (e: 'more'): void
}>()

const title = computed(() => {
  const query = props.state.query
  if (!query) return '实验版本'
  if (query.mode === 'source') return '本条历史'
  if (query.mode === 'favorites') return '全部收藏'
  return query.title ? `各版记录 · ${query.title}` : '各版记录'
})

const emptyText = computed(() => {
  const mode = props.state.query?.mode
  if (mode === 'favorites') return '还没有收藏的实验版本。'
  if (mode === 'versions') return '该应用暂无版本记录。'
  return '当前来源暂无实验，可在下方输入要求新建。'
})

const hasMore = computed(() => props.state.items.length > 0
  && props.state.cursor !== null
  && !props.state.loading && !props.state.loadingMore && !props.state.error)

function keyFor(item: VersionSummary) {
  return itemKey(props.state.query?.mode ?? 'source', item)
}

function canRestore(item: VersionSummary) {
  return sameSource(item, props.source)
    && item.head_version !== undefined
    && item.version !== item.head_version
}
</script>
<template>
  <section class="version-center" aria-label="实验版本管理">
    <div class="vc-head">
      <strong class="vc-title">{{ title }}</strong>
      <span v-if="state.loading" class="vc-status" role="status">正在加载…</span>
    </div>
    <div v-if="state.error" class="vc-error" role="alert">
      <span>{{ state.error }}</span>
      <button type="button" @click="emit('retry')">
        {{ state.loaded && state.items.length ? '重试加载更多' : '重试加载' }}
      </button>
    </div>
    <p v-else-if="state.loaded && !state.loading && !state.items.length" class="vc-empty" role="status">
      {{ emptyText }}
    </p>
    <ul v-if="state.items.length" class="vc-list" aria-label="实验版本列表">
      <li
        v-for="item in state.items"
        :key="keyFor(item)"
        class="vc-item"
        :class="{ current: viewing[item.app_id] === item.version }"
      >
        <div class="vc-main">
          <button
            type="button"
            class="vc-open"
            :aria-current="viewing[item.app_id] === item.version ? 'true' : undefined"
            @click="emit('open', item)"
          >{{ item.favorite ? '★ ' : '' }}{{ item.title }} · v{{ item.version }}</button>
          <span v-if="item.instruction" class="vc-inst">{{ item.instruction.slice(0, 46) }}</span>
          <span class="vc-tags">
            <span v-for="tag in versionTags(item, viewing[item.app_id])" :key="tag" class="vc-tag">{{ tag }}</span>
          </span>
        </div>
        <div class="vc-actions">
          <button
            type="button"
            :aria-pressed="item.favorite"
            :disabled="busy.includes(item.app_id) || restoring === item.app_id"
            @click="emit('favorite', item)"
          >{{ item.favorite ? '取消收藏' : '收藏' }}</button>
          <button
            v-if="canRestore(item)"
            type="button"
            :disabled="restoring === item.app_id"
            @click="emit('restore', item)"
          >{{ restoring === item.app_id ? '正在恢复…' : '恢复为新版' }}</button>
          <button type="button" :disabled="restoring === item.app_id" @click="emit('open', item)">查看</button>
        </div>
      </li>
    </ul>
    <div v-if="hasMore || state.loadingMore" class="vc-more">
      <button type="button" :disabled="state.loadingMore" @click="emit('more')">
        {{ state.loadingMore ? '正在加载更多…' : '更多' }}
      </button>
    </div>
  </section>
</template>
<style scoped>
.version-center{color:var(--text-primary,CanvasText);font:14px/1.6 system-ui;min-width:0;max-width:100%;overflow-wrap:anywhere;text-align:left;white-space:normal;margin-block:6px}
.version-center :is(button){box-sizing:border-box;background:var(--bg-card,Canvas);color:inherit;border:1px solid var(--bg-divider,#8886);border-radius:8px;padding:5px 10px;margin:3px;max-width:100%;cursor:pointer}
.version-center button:hover{border-color:currentColor}
.version-center button:disabled{opacity:.5;cursor:default}
.vc-head{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.vc-title{font-weight:600}
.vc-status,.vc-empty{font-size:12px;color:var(--text-secondary,#666);margin:2px 0}
.vc-error{display:flex;flex-wrap:wrap;gap:6px;align-items:center;border:1px solid #d66;border-radius:8px;padding:6px 8px;margin:6px 0}
.vc-list{list-style:none;padding:0;margin:6px 0;display:flex;flex-direction:column;gap:6px}
.vc-item{display:flex;flex-wrap:wrap;gap:6px;justify-content:space-between;align-items:flex-start;border:1px solid var(--bg-divider,#8884);border-radius:10px;padding:8px;min-width:0}
.vc-item.current{border-color:var(--accent,#418ade)}
.vc-main{display:flex;flex-wrap:wrap;gap:4px;align-items:center;min-width:0;flex:1 1 220px}
.vc-open{font-weight:600;text-align:left;white-space:normal}
.vc-inst{font-size:12px;color:var(--text-secondary,#666);min-width:0;overflow-wrap:anywhere}
.vc-tags{display:inline-flex;flex-wrap:wrap;gap:4px}
.vc-tag{font-size:11px;border:1px solid var(--bg-divider,#8886);border-radius:999px;padding:1px 7px;white-space:nowrap}
.vc-actions{display:flex;flex-wrap:wrap;gap:2px;align-items:center}
.vc-more{display:flex;flex-wrap:wrap;justify-content:flex-start}
</style>
