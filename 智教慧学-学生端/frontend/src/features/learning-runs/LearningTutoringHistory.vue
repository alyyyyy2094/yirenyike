<script setup lang="ts">
import type { LearningTutoring } from '@/api/learningRuns'
import LearningMarkdown from './LearningMarkdown.vue'
import ConversationProcess from './ConversationProcess.vue'
import { tutoringProcess } from './conversationProcess'
import TutoringBfsExample from './TutoringBfsExample.vue'

defineProps<{ records: LearningTutoring[]; disabled?: boolean; replyable?: LearningTutoring[]; showExamples?: boolean; expandExamples?: boolean; conversation?: boolean }>()
const emit = defineEmits<{ followup: [record: LearningTutoring]; retry: [record: LearningTutoring] }>()
const statusText: Partial<Record<LearningTutoring['status'], string>> = {
  pending: '正在生成回复。可以先继续学习，稍后回来查看。',
  deferred: '资料或作答记录尚未就绪，这次未发起辅导。',
  failed: '这次未能给出回复。再次请求会使用一次辅导额度。',
  stale: '活动已经变化，这次的回复未采用。',
}
function sourceUrl(url: string | null) {
  try { const parsed = new URL(url ?? ''); return parsed.protocol === 'https:' && !parsed.username && !parsed.password ? parsed.href : undefined } catch { return undefined }
}
</script>

<template>
  <article v-for="record in records" :key="record.id" class="tutor-turn" :class="{ 'conversation-turn': conversation }">
    <div class="tutor-message user-message">
      <small>你<span v-if="record.reply_to_id"> · 追问</span></small>
      <p>{{ record.student_question }}</p>
    </div>
    <div class="tutor-message" :class="{ 'conversation-resource-reply': conversation && record.result?.bfs_example }">
      <small>AI 辅导 · {{ record.target_kind === 'submitted_attempt' ? '作答讲解' : record.request_kind === 'hint' ? '思路提示' : '阅读讲解' }}</small>
      <p v-if="statusText[record.status]">{{ statusText[record.status] }}</p>
      <LearningMarkdown v-if="record.result" :content="record.result.text" />
      <section v-if="record.result?.supplementary_text" aria-label="结合相关资料补充" class="tutor-supplement">
        <strong>结合相关资料补充</strong>
        <LearningMarkdown :content="record.result.supplementary_text" />
      </section>
      <TutoringBfsExample v-if="showExamples && (conversation || replyable?.includes(record)) && record.result?.bfs_example"
        :topic="record.result.bfs_example" :expanded="expandExamples" />
      <details v-if="record.result?.citations?.length || record.result?.supplementary_citations?.length || record.result?.retrieval">
        <summary>查看依据</summary>
        <ul v-if="record.result?.citations?.length">
          <li v-for="source in record.result.citations" :key="source.resource_id">{{ source.title }}</li>
        </ul>
        <ul v-if="record.result?.supplementary_citations?.length">
          <li v-for="source in record.result.supplementary_citations" :key="source.resource_id">
            {{ source.source_kind === 'public' ? '公开教材' : '本人可见资料' }}：
            <a v-if="sourceUrl(source.url)" :href="sourceUrl(source.url)" target="_blank" rel="noopener noreferrer">{{ source.title }}</a>
            <span v-else>{{ source.title }}</span>
          </li>
        </ul>
        <p v-if="record.result?.supplementary_verified">补充解释的关键结论已核对。</p>
        <p v-if="record.result?.retrieval?.public_status === 'unavailable'">本次公开教材暂未读到可用内容。</p>
        <p v-if="record.result?.retrieval?.status === 'unavailable'">本次没有取得补充来源，回复依据当前内容。</p>
      </details>
      <div v-if="replyable?.includes(record)" class="tutor-message-actions">
        <button v-if="record.status === 'completed' && record.result" type="button" :disabled="disabled" @click="emit('followup', record)">追问这条</button>
        <button v-else-if="['failed', 'stale'].includes(record.status)" type="button" :disabled="disabled" @click="emit('retry', record)">重新请求</button>
      </div>
      <ConversationProcess :steps="tutoringProcess(record)" :open="expandExamples" />
    </div>
  </article>
</template>

<style scoped>
.tutor-turn { display: grid; gap: 10px; margin-bottom: 18px; min-width: 0; }
.tutor-message { justify-self: start; width: fit-content; max-width: 96%; min-width: 0; padding: 9px 13px; border-radius: 12px 12px 12px 3px; background: var(--bg-container); overflow-wrap: anywhere; }
.user-message { justify-self: end; max-width: 86%; border-radius: 12px 12px 3px 12px; background: var(--accent-soft); }
.tutor-message small, .tutor-message details { color: var(--text-secondary); font-size: 12px; }
.tutor-message p { margin: 4px 0; }
.user-message p { white-space: pre-wrap; }
.tutor-message details { margin-top: 7px; }
.tutor-message summary { cursor: pointer; }
.tutor-message ul { margin: 5px 0; padding-inline-start: 18px; }
.tutor-message a, .tutor-message-actions button { color: var(--color-primary); }
.tutor-supplement { border-top: 1px solid var(--bg-divider); margin-top: 8px; padding-top: 8px; font-size: 13px; }
.tutor-message-actions button { padding: 4px 0 0; border: 0; background: transparent; font: inherit; font-size: 12px; cursor: pointer; }
.tutor-message-actions button:disabled { opacity: .55; cursor: default; }
</style>
