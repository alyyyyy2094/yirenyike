<script setup lang="ts">
import type { RuntimeWaitOption } from '@/api/teachingRuntime'
import RuntimeWaitCard from './RuntimeWaitCard.vue'

const props = defineProps<{
  archived: boolean
  notice: string
  error: string
  conversation: string
  busy: boolean
  activeTurn: string | null
  waitId: string
  waitPrompt: string
  waitOptions: RuntimeWaitOption[]
  waitAllowFreeText: boolean
  waitFreeTextLabel: string
  waitKind: string | null
}>()
const emit = defineEmits<{
  restoreConversation: []
  reloadConversation: []
  resumeWait: [payload?: { selectedOption: string | null; answer: string }]
  pauseWait: []
}>()
</script>

<template>
  <p v-if="props.archived" class="runtime-chat-status" role="status">
    这段对话已归档。恢复后可以继续发送。
    <button type="button" class="runtime-chat-icon" @click="emit('restoreConversation')">恢复对话</button>
  </p>
  <p v-else-if="props.notice" class="runtime-chat-status" role="status">{{ props.notice }}</p>

  <p v-if="props.error" class="runtime-chat-error" role="alert">
    {{ props.error }}
    <button v-if="props.conversation && !props.busy" class="runtime-chat-icon" type="button" @click="emit('reloadConversation')">
      {{ props.activeTurn ? '重新连接' : '刷新对话' }}
    </button>
  </p>
  <RuntimeWaitCard
    v-if="props.waitId"
    :prompt="props.waitPrompt"
    :options="props.waitOptions"
    :allow-free-text="props.waitAllowFreeText"
    :free-text-label="props.waitFreeTextLabel"
    use-composer
    :disabled="props.busy || props.archived"
    @resume="emit('resumeWait', $event)"
  />
  <button v-if="props.waitId && props.waitKind !== 'approval'" :disabled="props.busy"
    type="button" class="runtime-chat-icon runtime-pause-wait" @click="emit('pauseWait')">先放一放</button>
</template>

<style scoped>
.runtime-chat-status { font-size: 12px; color: var(--text-secondary); }
.runtime-chat-error { color: var(--red); font-size: 13px; }
.runtime-chat-icon { font-size: 12px; color: var(--color-primary); background: transparent; border: 0; cursor: pointer; text-decoration: underline; }
</style>
