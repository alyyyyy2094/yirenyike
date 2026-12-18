<script setup lang="ts">
import { computed } from 'vue'
import RuntimeTracePanel from './RuntimeTracePanel.vue'
import RuntimeLiveViewItem from './RuntimeLiveViewItem.vue'
import {
  activeLiveViews, deferredLiveViews, type RuntimeLiveReply, type RuntimeLiveView,
} from './runtimeLive'
import { answerBasisLabel, replySourceLabels } from './runtimeChat'

const props = defineProps<{ reply: RuntimeLiveReply; turnId?: string }>()
interface Segment {
  key: string
  text?: string
  view?: RuntimeLiveView
  deferred?: RuntimeLiveView
}
function artifactId(view: RuntimeLiveView) {
  return typeof view.scene.artifact_id === 'string' ? view.scene.artifact_id : ''
}
function segmentView(segment: Segment) {
  return segment.view as RuntimeLiveView
}
function segmentDeferred(segment: Segment) {
  return segment.deferred as RuntimeLiveView
}
const activeViews = computed(() => activeLiveViews(props.reply))
const deferredViews = computed(() => deferredLiveViews(props.reply))
const answerBasisText = computed(() => answerBasisLabel(props.reply.answerBasis?.mode))
const sourceLabels = computed(() => replySourceLabels(props.reply.text))
const activeIds = computed(() => new Set(activeViews.value.map(artifactId)))
const segments = computed<Segment[] | null>(() => {
  const anchors = [...props.reply.anchors].sort((left, right) => left.end - right.end || left.start - right.start)
  if (!anchors.length) return null
  const chars = Array.from(props.reply.text)
  if (!chars.length || anchors.some(item => item.start < 0 || item.end < item.start || item.end > chars.length)) {
    return null
  }
  const byId = new Map(props.reply.views.map(view => [artifactId(view), view]))
  if (!anchors.some(item => byId.has(item.artifact_id))) return null
  const rows: Segment[] = []
  const used = new Set<string>()
  let cursor = 0
  const pushText = (to: number) => {
    if (to > cursor) rows.push({ key: `text-${cursor}`, text: chars.slice(cursor, to).join('') })
    cursor = Math.max(cursor, to)
  }
  const pushView = (view: RuntimeLiveView | undefined) => {
    if (!view) return
    const id = artifactId(view)
    if (!id || used.has(id)) return
    used.add(id)
    rows.push(activeIds.value.has(id)
      ? { key: `view-${id}`, view }
      : { key: `deferred-${id}`, deferred: view })
  }
  for (const anchor of anchors) {
    pushText(anchor.end)
    pushView(byId.get(anchor.artifact_id))
  }
  pushText(chars.length)
  for (const view of activeViews.value) pushView(view)
  for (const view of deferredViews.value) pushView(view)
  return rows
})
</script>

<template>
  <article class="runtime-chat-message assistant runtime-chat-live">
    <div class="runtime-chat-bubble">
      <RuntimeTracePanel :steps="props.reply.steps" active />
      <p v-if="answerBasisText" class="runtime-answer-basis" data-testid="answer-basis">
        {{ answerBasisText }}
      </p>
      <div v-if="sourceLabels.length" class="runtime-source-labels" data-testid="personal-source-labels">
        <span v-for="label in sourceLabels" :key="label" class="runtime-source-label">{{ label }}</span>
      </div>
      <p v-if="props.reply.notice" class="runtime-chat-live-notice" role="status">{{ props.reply.notice }}</p>
      <template v-if="segments">
        <template v-for="segment in segments" :key="segment.key">
          <div v-if="segment.text" class="runtime-chat-live-text" aria-live="off">{{ segment.text }}</div>
          <RuntimeLiveViewItem v-else-if="segment.view" :view="segmentView(segment)" :turn-id="props.turnId" />
          <details v-else-if="segment.deferred" class="runtime-chat-live-deferred">
            <summary>已校验视图 · {{ segmentDeferred(segment).kind }}（终态展开）</summary>
          </details>
        </template>
      </template>
      <template v-else>
        <div v-if="props.reply.text" class="runtime-chat-live-text" aria-live="off">{{ props.reply.text }}</div>
        <RuntimeLiveViewItem v-for="view in activeViews" :key="artifactId(view) || view.kind"
          :view="view" :turn-id="props.turnId" />
        <details v-if="deferredViews.length" class="runtime-chat-live-deferred">
          <summary>另有 {{ deferredViews.length }} 个已校验视图（终态展开）</summary>
          <ul>
            <li v-for="view in deferredViews" :key="artifactId(view) || view.kind">{{ view.kind }}</li>
          </ul>
        </details>
      </template>
    </div>
  </article>
</template>

<style scoped>
.runtime-chat-message { display: flex; gap: 10px; align-items: flex-start; padding: 0; background: transparent; }
.runtime-chat-bubble { min-width: 0; max-width: min(100%, 46rem); color: var(--text-primary); }
.runtime-chat-live-notice { margin: 6px 0; color: var(--text-secondary); font-size: 13px; }
.runtime-answer-basis {
  display: inline-block; margin: 0 0 6px; padding: 2px 8px; border-radius: 999px;
  border: 1px solid var(--bg-divider, #313244); background: var(--bg-secondary);
  color: var(--text-secondary, #a6adc8); font-size: 11.5px; line-height: 1.5;
}
.runtime-source-labels { display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 6px; }
.runtime-source-label {
  display: inline-block; padding: 2px 8px; border-radius: 999px;
  border: 1px solid var(--accent-border, #313244); background: var(--accent-soft, var(--bg-secondary));
  color: var(--color-primary, #f5c2e7); font-size: 11.5px; line-height: 1.5;
}
.runtime-chat-live-text { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 16px; line-height: 1.85; margin-block-start: 10px; }
.runtime-chat-live-deferred { margin-block-start: 10px; color: var(--text-secondary); font-size: 13px; }
.runtime-chat-live-deferred summary { cursor: pointer; }
.runtime-chat-live-deferred ul { margin: 4px 0 0; padding-inline-start: 20px; }
</style>
