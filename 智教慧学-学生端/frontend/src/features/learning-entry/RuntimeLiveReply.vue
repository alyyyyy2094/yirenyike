<script setup lang="ts">
import type { RuntimeActivity } from './runtimeActivity'
import RuntimeTracePanel from './RuntimeTracePanel.vue'

const props = defineProps<{
  reply: { text: string; steps: RuntimeActivity[] }
}>()
</script>

<template>
  <article class="runtime-chat-message assistant runtime-chat-live">
    <div class="runtime-chat-bubble">
      <RuntimeTracePanel :steps="props.reply.steps" active />
      <div v-if="props.reply.text" class="runtime-chat-live-text" aria-live="off">{{ props.reply.text }}</div>
    </div>
  </article>
</template>

<style scoped>
.runtime-chat-message { display: flex; gap: 10px; align-items: flex-start; padding: 0; background: transparent; }
.runtime-chat-bubble { min-width: 0; max-width: min(100%, 46rem); color: var(--text-primary); }
.runtime-chat-live-text { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 16px; line-height: 1.85; margin-block-start: 10px; }
</style>
