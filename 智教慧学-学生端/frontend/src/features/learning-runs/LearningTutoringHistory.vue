<script setup lang="ts">
import type { LearningTutoring } from '@/api/learningRuns'
import LearningMarkdown from './LearningMarkdown.vue'
defineProps<{ records: LearningTutoring[] }>()
const labels: Record<string, string> = { pending: '辅导正在生成', completed: '辅导已保存', deferred: '先处理记录或资源问题', failed: '本次未得到可用辅导', stale: '活动已变化，本次结果未采用' }
function sourceUrl(url: string | null) {
  try { const parsed = new URL(url ?? ''); return parsed.protocol === 'https:' && !parsed.username && !parsed.password ? parsed.href : undefined } catch { return undefined }
}
</script>

<template>
  <article v-for="record in records" :key="record.id" class="tutoring-result" aria-live="polite">
    <strong>{{ record.target_kind === 'submitted_attempt' ? '提交后讲解' : record.request_kind === 'hint' ? 'AI提示' : '资料解释' }} · {{ labels[record.status] }}</strong>
    <p>你的疑问：{{ record.student_question }}</p>
    <LearningMarkdown v-if="record.result" :content="record.result.text" />
    <p v-if="record.result?.citations?.length" class="muted">依据：{{ record.result.citations.map(c => c.title).join('、') }}</p>
    <section v-if="record.result?.supplementary_text" aria-label="有来源的补充解释">
      <strong>结合相关资料补充</strong>
      <p v-if="record.result.supplementary_verified" class="muted">以下关键结论已经核对，结合你的疑问选择讲解重点。</p>
      <LearningMarkdown :content="record.result.supplementary_text" />
      <p v-for="source in record.result.supplementary_citations" :key="source.resource_id" class="muted">
        {{ source.source_kind === 'public' ? '公开教材' : '本人可见资料' }}：
        <a v-if="sourceUrl(source.url)" :href="sourceUrl(source.url)" target="_blank" rel="noopener noreferrer">{{ source.title }}</a>
        <span v-else>{{ source.title }}</span>
      </p>
    </section>
    <p v-if="record.result?.retrieval?.public_status === 'unavailable'" class="muted">本次公开教材暂未读到可用内容，回答仅使用已取得的资料。</p>
    <p v-if="record.result?.retrieval?.status === 'unavailable'" class="muted">本次没有取得补充来源，可关闭补充资料后只讨论当前内容，或稍后再问。</p>
    <p v-if="record.status === 'pending'">可刷新读取已保存状态。超过90秒仍未完成时，可主动重新请求。</p>
    <p v-if="record.status === 'deferred'">本次暂未调用辅导模型。请按上面的原因处理记录或资源问题，再读取任务状态；仍可查看已有记录。</p>
    <p v-if="['failed', 'stale'].includes(record.status)">需要时请主动再次请求，失败也占用辅导次数；仍可继续原活动。</p>
    <small v-if="record.status === 'completed'">{{ record.result?.model }} · 刷新可再次查看</small>
  </article>
</template>

<style scoped>
.tutoring-result { border: 1px solid var(--bg-divider); border-radius: 8px; padding: 15px 18px; margin: 14px 0; background: var(--bg-container); font-size: 13px; line-height: 1.85; }
strong { font-weight: 500; } p { margin: 8px 0; } .muted, small { color: var(--text-tertiary); font-size: 12px; }
</style>
