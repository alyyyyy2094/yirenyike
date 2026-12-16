<script setup lang="ts">
import { computed, ref } from 'vue'
import LabLibrary from './labs/LabLibrary.vue'
import { History, MessageSquarePlus } from 'lucide-vue-next'
import type { RuntimeMaterial } from '@/api/teachingRuntime'

const props = defineProps<{
  courseId: number | null
  busy: boolean
  historyBusy: boolean
  materialBusy: boolean
  waitId: string
  waitAllowFreeText: boolean
  taskActive: boolean
  archived: boolean
  draft: string
  material: RuntimeMaterial | null
  materialStatus: string
  pdfSelection: { file: File; start: number | string; end: number | string } | null
  readingQuoteLabel: string
}>()
const emit = defineEmits<{
  'update:draft': [value: string]
  'update:material': [value: RuntimeMaterial | null]
  'update:pdfSelection': [value: { file: File; start: number | string; end: number | string } | null]
  send: []
  newConversation: []
  showConversations: []
  chooseMaterial: [event: Event]
  readPdfSelection: []
  clearReadingQuote: []
  clearMaterial: []
}>()

const composer = ref<HTMLTextAreaElement>()
const canSend = computed(() => !props.busy && !props.materialBusy && !props.historyBusy
  && !!props.draft.trim() && !!props.courseId && !props.archived)

function updateDraft(event: Event) {
  emit('update:draft', (event.target as HTMLTextAreaElement).value)
}

function updateMaterialText(event: Event) {
  if (!props.material) return
  emit('update:material', { ...props.material, text: (event.target as HTMLTextAreaElement).value })
}

function updatePdfStart(event: Event) {
  if (!props.pdfSelection) return
  emit('update:pdfSelection', { ...props.pdfSelection, start: (event.target as HTMLInputElement).value })
}

function updatePdfEnd(event: Event) {
  if (!props.pdfSelection) return
  emit('update:pdfSelection', { ...props.pdfSelection, end: (event.target as HTMLInputElement).value })
}

function composerEnter(event: KeyboardEvent) {
  if (event.isComposing) return
  event.preventDefault()
  if (canSend.value) emit('send')
}

function focus() {
  composer.value?.focus()
}

function appendQuestion(question: string) {
  emit('update:draft', props.draft ? props.draft + '\n' + question : question)
  focus()
}
defineExpose({ focus })
</script>

<template>
  <div class="runtime-chat-dock">
    <div v-if="props.courseId" class="runtime-chat-dock-actions" role="group" aria-label="会话操作">
      <LabLibrary :can-ask="!props.archived && !props.waitId && !props.busy" @ask="appendQuestion" />
      <button type="button" class="ws-btn small" @click="emit('newConversation')">
        <MessageSquarePlus :size="14" aria-hidden="true" />新对话
      </button>
      <button type="button" class="ws-btn small" aria-haspopup="dialog" @click="emit('showConversations')">
        <History :size="14" aria-hidden="true" />对话历史
      </button>
    </div>
    <form class="runtime-chat-composer" @submit.prevent="emit('send')">
      <div v-if="props.pdfSelection" class="runtime-pdf-range">
        <span>{{ props.pdfSelection.file.name }}</span>
        <label>起始页 <input :value="props.pdfSelection.start" type="number" min="1" @input="updatePdfStart"></label>
        <label>结束页 <input :value="props.pdfSelection.end" type="number" min="1" placeholder="末页" @input="updatePdfEnd"></label>
        <button type="button" @click="emit('readPdfSelection')">识别</button>
        <button type="button" @click="emit('update:pdfSelection', null)">取消</button>
      </div>
      <div v-if="props.readingQuoteLabel" class="runtime-reading-quote">
        <span>引用：{{ props.readingQuoteLabel }}</span>
        <button type="button" class="runtime-chat-icon" @click="emit('clearReadingQuote')">取消引用</button>
      </div>
      <div v-else-if="props.material" class="runtime-material">
        <label for="runtime-material-excerpt">{{ props.material.name }}</label>
        <button type="button" class="runtime-chat-icon" @click="emit('clearMaterial')">移除</button>
        <textarea id="runtime-material-excerpt" :value="props.material.text" :disabled="props.busy" maxlength="6000" rows="4" @input="updateMaterialText" />
      </div>
      <p v-if="props.materialStatus" class="runtime-material-status" role="status">{{ props.materialStatus }}</p>
      <div class="runtime-chat-row">
        <label class="runtime-chat-attachment" title="添加题图或材料" aria-label="添加题图或材料">
          <span aria-hidden="true">{{ props.materialBusy ? '…' : '＋' }}</span>
          <input type="file" accept=".txt,.md,.csv,.pdf,.png,.jpeg,.jpg,.webp"
            :disabled="props.busy || props.materialBusy || props.historyBusy || !!props.waitId || !!props.readingQuoteLabel || !props.courseId || props.archived"
            aria-label="添加题图或材料" @change="emit('chooseMaterial', $event)">
        </label>
        <textarea ref="composer" :value="props.draft" :disabled="props.busy || props.historyBusy || !props.courseId || props.archived" maxlength="4000"
          :placeholder="props.readingQuoteLabel ? '问这段内容，例如“为什么是这一步？”' : props.waitId && props.waitAllowFreeText ? '回答、补充条件或请我给提示' : props.taskActive ? '问学习助手：例如“这一步为什么这样做？”' : '提问或带练，例如“KMP 带练”'"
          aria-label="学习助手输入" rows="1" @input="updateDraft" @keydown.enter.exact="composerEnter" />
        <button type="submit" :disabled="!canSend">发送</button>
      </div>
    </form>
    <slot />
  </div>
</template>

<style scoped>
.runtime-chat-dock { position: sticky; bottom: 0; z-index: 2; padding: 8px 0 2px; background: var(--bg-primary); }
.runtime-chat-dock-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 6px; margin-block-end: 10px; }
.runtime-chat-composer { padding: 0; }
.runtime-reading-quote { display: flex; align-items: center; gap: 8px; margin: 0 0 6px 10px; color: var(--text-secondary); font-size: 13px; }
.runtime-material { display: grid; grid-template-columns: 1fr auto; gap: 6px; align-items: center; }
.runtime-pdf-range { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; font-size: 13px; }
.runtime-pdf-range > span { flex-basis: 100%; overflow-wrap: anywhere; }
.runtime-pdf-range input { width: 5em; color: inherit; background: var(--bg-secondary); }
.runtime-material textarea { grid-column: 1 / -1; width: 100%; color: inherit; background: var(--bg-secondary); }
.runtime-material-status { margin: 0 0 6px; color: var(--text-secondary); font-size: 12px; }
.runtime-chat-attachment {
  position: relative; display: grid; flex: 0 0 40px; min-height: 40px; place-items: center;
  border-radius: 10px; font-size: 22px; cursor: pointer;
}
.runtime-chat-attachment:focus-within { outline: 2px solid var(--color-primary); }
.runtime-chat-attachment:has(input:disabled) { opacity: .5; cursor: default; }
.runtime-chat-attachment input { position: absolute; inset: 0; width: 100%; opacity: 0; cursor: inherit; }
.runtime-chat-row { display: flex; gap: 8px; }
.runtime-chat-row textarea { min-width: 0; flex: 1; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--bg-divider); background: var(--bg-content); color: inherit; font: inherit; resize: vertical; }
.runtime-chat-row button { padding: 8px 14px; border-radius: 8px; border: 1px solid var(--bg-divider); background: var(--color-primary); color: var(--color-on-primary); font-weight: 600; }
.runtime-chat-row button:disabled { opacity: .5; }
.runtime-chat-composer .runtime-chat-row { align-items: center; padding: 9px 9px 9px 10px; border: 1px solid var(--border-strong); border-radius: var(--radius-lg); background: var(--bg-secondary); }
.runtime-chat-composer .runtime-chat-row textarea { border: 0; background: transparent; padding: 8px 0; min-height: 24px; }
@media (max-width: 640px) {
  .runtime-chat-composer .runtime-chat-row textarea { min-height: 38px; line-height: 1.45; }
}
.runtime-chat-composer .runtime-chat-row button { height: 40px; min-width: 58px; padding: 0 14px; border: 0; border-radius: var(--radius-sm); background: var(--color-primary); }
.runtime-chat-composer small { display: block; margin-top: 6px; color: var(--text-secondary); }
@media (max-width: 640px) {
  .runtime-chat-row { flex-wrap: wrap; }
  .runtime-chat-row select { flex: 1 1 100%; }
}

.runtime-chat-composer .runtime-chat-row {
  box-shadow: 0 5px 16px rgb(43 24 36 / 4%);
  transition: border-color 180ms, box-shadow 180ms;
}
.runtime-chat-composer .runtime-chat-row:focus-within {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.runtime-chat-composer .runtime-chat-row textarea { line-height: 24px; font-size: 16px; }
.runtime-chat-row button { min-height: 40px; }
@media (max-width: 520px) {
  .runtime-chat-composer .runtime-chat-row { gap: 5px; padding: 6px; }
}
</style>
