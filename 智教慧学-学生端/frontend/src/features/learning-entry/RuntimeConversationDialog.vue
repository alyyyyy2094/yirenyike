<script setup lang="ts">
import { ref } from 'vue'
import type { RuntimeConversation } from '@/api/teachingRuntime'
import ConversationHistoryDialog from './ConversationHistoryDialog.vue'

const props = defineProps<{
  courseId: number | null
  rows: RuntimeConversation[]
  currentId: string
  legacyId: string
  query: string
  includeArchived: boolean
  loading: boolean
  error: string
  hasMore: boolean
  hasActions: boolean
  selected: RuntimeConversation | null
  editingTitle: boolean
  renameDraft: string
  saving: boolean
}>()
const emit = defineEmits<{
  filter: [query: string, includeArchived: boolean]
  select: [id: string]
  more: []
  archive: [id: string, archived: boolean]
  saveTitle: []
  toggleArchive: []
  editTitle: []
  cancelEdit: []
  'update:renameDraft': [value: string]
}>()
const dialog = ref<InstanceType<typeof ConversationHistoryDialog>>()

function open() {
  dialog.value?.open()
}

function close() {
  dialog.value?.close()
}

function isOpen() {
  return Boolean(dialog.value?.isOpen())
}

defineExpose({ open, close, isOpen })
</script>

<template>
  <ConversationHistoryDialog v-if="props.courseId" ref="dialog"
    :rows="props.rows" :current-id="props.currentId" :legacy-id="props.legacyId"
    :query="props.query" :include-archived="props.includeArchived" :loading="props.loading"
    :error="props.error" :has-more="props.hasMore" :has-actions="props.hasActions"
    @filter="(query, includeArchived) => emit('filter', query, includeArchived)"
    @select="id => emit('select', id)" @more="emit('more')"
    @archive="(id, archived) => emit('archive', id, archived)">
    <div v-if="props.selected" class="runtime-conversations-actions">
      <form v-if="props.editingTitle" @submit.prevent="emit('saveTitle')">
        <input :value="props.renameDraft" class="ws-search" maxlength="120" aria-label="对话名称"
          @input="emit('update:renameDraft', ($event.target as HTMLInputElement).value)">
        <button type="submit" class="ws-btn" :disabled="!props.renameDraft.trim() || props.saving">保存</button>
        <button type="button" class="ws-btn" @click="emit('cancelEdit')">取消</button>
      </form>
      <template v-else>
        <button type="button" class="ws-btn" :disabled="props.saving" @click="emit('editTitle')">重命名当前对话</button>
        <button type="button" class="ws-btn" :disabled="props.saving" @click="emit('toggleArchive')">
          {{ props.selected.archived_at ? '恢复当前对话' : '归档当前对话' }}
        </button>
      </template>
    </div>
  </ConversationHistoryDialog>
</template>

<style scoped>
.runtime-conversations-actions, .runtime-conversations-actions form { display: flex; flex-wrap: wrap; gap: 6px; width: 100%; }
.runtime-conversations-actions input { min-width: min(165px, 100%); flex: 1; }
</style>
