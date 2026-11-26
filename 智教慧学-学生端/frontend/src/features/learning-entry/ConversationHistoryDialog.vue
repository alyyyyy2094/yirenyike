<script setup lang="ts">
import { ref } from 'vue'
import { X } from 'lucide-vue-next'
import type { RuntimeConversation } from '@/api/teachingRuntime'
import { formatUtcDateTime } from '@/utils/datetime'

const props = defineProps<{
  rows: RuntimeConversation[]; currentId: string; legacyId: string; query: string; includeArchived: boolean
  loading: boolean; error: string; hasMore: boolean; hasActions: boolean
}>()
const emit = defineEmits<{
  filter: [query: string, includeArchived: boolean]; select: [id: string]; more: []
  archive: [id: string, archived: boolean]
}>()
const dialog = ref<HTMLDialogElement>()
const search = ref('')

function open() {
  if (!dialog.value || dialog.value.open) return
  search.value = props.query
  dialog.value.showModal()
}

function close() {
  if (dialog.value?.open) dialog.value.close()
}

function clearSearch() {
  search.value = ''
  emit('filter', '', props.includeArchived)
}

defineExpose({ open, close, isOpen: () => dialog.value?.open === true })
</script>

<template>
  <dialog ref="dialog" class="ws-reader-dialog chat-history" aria-labelledby="chat-history-title" @keydown.esc.stop>
    <header class="ws-reader-header">
      <h2 id="chat-history-title">对话历史</h2>
      <button type="button" class="ws-icon-btn" aria-label="关闭对话历史" @click="close"><X :size="18" /></button>
    </header>
    <div class="chat-history-body">
      <form class="chat-history-search" @submit.prevent="emit('filter', search, includeArchived)">
        <input v-model="search" class="ws-search" type="search" maxlength="120" autofocus
          placeholder="搜索标题或你发过的消息" aria-label="搜索历史对话">
        <button type="submit" class="ws-btn">搜索</button>
        <button v-if="query || search" type="button" class="ws-btn" @click="clearSearch">清除</button>
      </form>
      <label class="chat-history-archive">
        <input type="checkbox" :checked="includeArchived" @change="emit('filter', search, ($event.target as HTMLInputElement).checked)">
        包含已归档对话
      </label>
      <p v-if="loading" class="ws-muted" role="status">正在读取对话…</p>
      <div v-if="error" class="chat-history-error">
        <p class="ws-note ws-danger" role="alert">{{ error }}</p>
        <button type="button" class="ws-btn" @click="emit('filter', query, includeArchived)">重试读取</button>
      </div>
      <p v-if="!loading && !error && !rows.length" class="ws-muted">
        {{ query ? '没有匹配的对话。' : '这里还没有对话。' }}
      </p>
      <ul v-if="rows.length || (legacyId && !query)" class="chat-history-list" aria-label="对话列表">
        <li v-for="item in rows" :key="item.id" class="chat-history-row">
          <button type="button" class="chat-history-select" :aria-current="item.id === currentId ? 'true' : undefined" @click="emit('select', item.id)">
            <strong>{{ item.title }}</strong>
            <span>
              <time :datetime="item.updated_at">{{ formatUtcDateTime(item.updated_at) }}</time>
              <span v-if="item.id === currentId"> · 当前对话</span>
              <span v-if="item.archived_at"> · 已归档</span>
            </span>
          </button>
          <button
            type="button"
            class="chat-history-archive-action"
            :aria-label="item.archived_at ? `恢复对话 ${item.title}` : `归档对话 ${item.title}`"
            @click="emit('archive', item.id, !item.archived_at)"
          >{{ item.archived_at ? '恢复' : '归档' }}</button>
        </li>
        <li v-if="legacyId && !query">
          <button type="button" :aria-current="legacyId === currentId ? 'true' : undefined" @click="emit('select', legacyId)">
            <strong>旧版对话记录</strong>
            <span v-if="legacyId === currentId">当前对话</span>
          </button>
        </li>
      </ul>
      <button v-if="hasMore" type="button" class="ws-btn" :disabled="loading" @click="emit('more')">加载更多对话</button>
    </div>
    <footer v-if="hasActions" class="ws-reader-footer">
      <slot />
    </footer>
  </dialog>
</template>

<style scoped>
.chat-history { width: min(570px, calc(100% - 32px)); }
.chat-history-body { min-height: 0; padding: 14px 16px; overflow-y: auto; }
.chat-history-search { display: flex; gap: 7px; }
.chat-history-search input { flex: 1; width: auto; min-width: 0; }
.chat-history-archive { display: flex; align-items: center; gap: 7px; margin: 12px 0; font-size: 13px; }
.chat-history-list { display: grid; gap: 8px; padding: 0; margin: 8px 0 12px; list-style: none; }
.chat-history-row { display: flex; gap: 6px; align-items: stretch; }
.chat-history-list button { display: grid; justify-content: stretch; gap: 5px; padding: 10px 12px; border: 1px solid var(--bg-divider); border-radius: 10px; text-align: start; color: var(--text-primary); background: var(--bg-primary); cursor: pointer; font: inherit; overflow-wrap: anywhere; }
.chat-history-select { flex: 1; width: auto; }
.chat-history-archive-action { flex: 0 0 auto; align-content: center; min-width: 52px; color: var(--text-secondary); font-size: 12px; }
.chat-history-list button:hover, .chat-history-list button[aria-current] { border-color: var(--color-primary); background: var(--accent-soft); }
.chat-history-list strong { font-size: 14px; }
.chat-history-list span { color: var(--text-secondary); font-size: 12px; }
</style>
