<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import RuntimeTracePanel from './RuntimeTracePanel.vue'
import type { RuntimeLiveReply, RuntimeLiveView } from './runtimeLive'

const PartitionLesson = defineAsyncComponent(() => import('./lesson/PartitionLesson.vue'))
const TraversalLesson = defineAsyncComponent(() => import('./lesson/TraversalLesson.vue'))
const PathLesson = defineAsyncComponent(() => import('./lesson/PathLesson.vue'))
const QuickSortLesson = defineAsyncComponent(() => import('./lesson/QuickSortLesson.vue'))

const props = defineProps<{ reply: RuntimeLiveReply }>()
function scene(view: RuntimeLiveView) {
  return view.scene as any
}
</script>

<template>
  <article class="runtime-chat-message assistant runtime-chat-live">
    <div class="runtime-chat-bubble">
      <RuntimeTracePanel :steps="props.reply.steps" active />
      <p v-if="props.reply.notice" class="runtime-chat-live-notice" role="status">{{ props.reply.notice }}</p>
      <div v-if="props.reply.text" class="runtime-chat-live-text" aria-live="off">{{ props.reply.text }}</div>
      <div v-for="(view, index) in props.reply.views" :key="String(view.scene.artifact_id || index)"
        class="runtime-chat-live-view" aria-label="已校验教学视图">
        <PartitionLesson v-if="view.kind === 'partition'" :scene="scene(view)" :can-act="false" />
        <TraversalLesson v-else-if="view.kind === 'traversal'" :scene="scene(view)" :can-act="false" />
        <PathLesson v-else-if="view.kind === 'path'" :scene="scene(view)" :can-act="false" />
        <QuickSortLesson v-else-if="view.kind === 'quicksort'" :scene="scene(view)" :can-act="false" />
      </div>
    </div>
  </article>
</template>

<style scoped>
.runtime-chat-message { display: flex; gap: 10px; align-items: flex-start; padding: 0; background: transparent; }
.runtime-chat-bubble { min-width: 0; max-width: min(100%, 46rem); color: var(--text-primary); }
.runtime-chat-live-notice { margin: 6px 0; color: var(--text-secondary); font-size: 13px; }
.runtime-chat-live-text { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 16px; line-height: 1.85; margin-block-start: 10px; }
.runtime-chat-live-view { margin-block-start: 10px; }
.runtime-chat-live-view + .runtime-chat-live-view { margin-block-start: 14px; }
</style>
