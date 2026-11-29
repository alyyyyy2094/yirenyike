<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import DiagnosticPracticePanel from './DiagnosticPracticePanel.vue'
import type { EvidenceSnapshot } from '@/api/studyPlan'

const props = defineProps<{
  snapshot: EvidenceSnapshot | null
  loading?: boolean
  error?: string
}>()
const route = useRoute()
const topicQuery = computed(() => typeof route.query.topic === 'string' ? route.query.topic : '')
const emit = defineEmits<{ retry: [] }>()

const factLabels: Record<string, string> = {
  verified_section: '已验证小节',
  verified_method: '已验证方法',
  learned_section: '已学小节',
  learned_method: '已学方法',
  completed_run: '已完成任务',
  in_progress_run: '进行中任务',
  attempt_record: '作答记录',
  review_due: '到期复习',
}
const confidenceLabels: Record<string, string> = { high: '高', medium: '中', low: '低' }
const facts = computed(() => (props.snapshot?.facts ?? []).slice(0, 10))
const hypotheses = computed(() => (props.snapshot?.hypotheses ?? []).slice(0, 8))
const unknowns = computed(() => (props.snapshot?.unknowns ?? []).slice(0, 8))
</script>

<template>
  <section class="aly-panel evidence-panel" aria-label="学情证据分区">
    <header class="panel-head">
      <div>
        <p class="eyebrow mono">证据快照</p>
        <h3>事实、观察与未知</h3>
        <p class="sub">事实只来自本人已落库记录；观察假设不是掌握度结论。</p>
      </div>
      <button class="aly-btn-ghost" :disabled="loading" @click="emit('retry')">
        {{ loading ? '读取中…' : '刷新证据' }}
      </button>
    </header>

    <p v-if="error" class="error">{{ error }}</p>
    <div v-else-if="!snapshot" class="muted">暂无证据快照。</div>
    <template v-else>
      <div class="counts">
        <span>已验证小节 {{ snapshot.counts.verified_sections }}</span>
        <span>已验证方法 {{ snapshot.counts.verified_methods }}</span>
        <span>已学方法 {{ snapshot.counts.learned_methods }}</span>
        <span>观察困难 {{ snapshot.counts.observed_difficulty }}</span>
        <span>待独立验证 {{ snapshot.counts.pending_verification }}</span>
        <span>未知小节 {{ snapshot.counts.unknown_sections }}</span>
      </div>

      <div class="columns">
        <div class="column">
          <h4>事实</h4>
          <ul>
            <li v-for="fact in facts" :key="fact.kind + fact.ref">
              <span class="tag fact">{{ factLabels[fact.kind] ?? fact.kind }}</span>
              <span class="label">{{ fact.label }}</span>
              <span v-if="fact.detail" class="detail">{{ fact.detail }}</span>
              <span v-if="fact.count > 1" class="count">×{{ fact.count }}</span>
            </li>
            <li v-if="!facts.length" class="empty">暂无已落库事实。</li>
          </ul>
          <p v-if="(snapshot.facts.length) > facts.length" class="more">
            还有 {{ snapshot.facts.length - facts.length }} 条事实
          </p>
        </div>

        <div class="column">
          <h4>观察假设</h4>
          <ul>
            <li v-for="item in hypotheses" :key="item.id">
              <span class="tag hypothesis">{{ item.status === 'observed' ? '观察' : '证据不足' }}</span>
              <span class="label">{{ item.claim }}</span>
              <span class="detail">{{ item.basis }} · 置信度 {{ confidenceLabels[item.confidence] }}</span>
            </li>
            <li v-if="!hypotheses.length" class="empty">暂无观察假设。</li>
          </ul>
          <p v-if="(snapshot.hypotheses.length) > hypotheses.length" class="more">
            还有 {{ snapshot.hypotheses.length - hypotheses.length }} 条假设
          </p>
        </div>

        <div class="column">
          <h4>未知</h4>
          <ul>
            <li v-for="item in unknowns" :key="item.section_uid">
              <span class="tag unknown">无记录</span>
              <span class="label">{{ item.section_name }}</span>
              <span class="detail">{{ item.reason }}</span>
            </li>
            <li v-if="!unknowns.length" class="empty">没有未知小节。</li>
          </ul>
          <p v-if="(snapshot.unknowns.length) > unknowns.length" class="more">
            还有 {{ snapshot.unknowns.length - unknowns.length }} 个未知小节
          </p>
        </div>
      </div>
      <DiagnosticPracticePanel :course-id="snapshot.course_id"
        :checks="snapshot.diagnostics ?? []" :topic-query="topicQuery" allow-catalog />
      <p class="note">{{ snapshot.note }}</p>
    </template>
  </section>
</template>

<style scoped lang="scss">
.evidence-panel { display: flex; flex-direction: column; gap: 12px; }
.panel-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.eyebrow { margin: 0 0 3px; font-size: 10px; color: var(--text-tertiary); letter-spacing: .05em; }
h3 { margin: 0; font-size: 15px; color: var(--text-primary); }
.sub { margin: 4px 0 0; font-size: 11px; line-height: 1.6; color: var(--text-tertiary); }
.counts { display: flex; gap: 8px; flex-wrap: wrap; }
.counts span { padding: 3px 8px; border: 1px solid var(--bg-divider); border-radius: 999px; background: var(--bg-content); font-size: 10px; color: var(--text-tertiary); }
.columns { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.column { min-width: 0; padding: 10px; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); background: var(--bg-content); }
.column h4 { margin: 0 0 8px; font-size: 12px; color: var(--text-primary); }
.column ul { display: flex; flex-direction: column; gap: 8px; margin: 0; padding: 0; list-style: none; }
.column li { display: flex; flex-direction: column; gap: 3px; font-size: 11px; line-height: 1.5; }
.tag { align-self: flex-start; padding: 1px 6px; border-radius: 999px; font-size: 9px; border: 1px solid var(--bg-divider); }
.tag.fact { color: var(--color-success, #2f9e6f); }
.tag.hypothesis { color: var(--color-warn, #d08a2e); }
.tag.unknown { color: var(--text-tertiary); }
.label { color: var(--text-secondary); overflow-wrap: anywhere; }
.detail { color: var(--text-tertiary); overflow-wrap: anywhere; }
.count { color: var(--text-tertiary); font-size: 10px; }
.empty, .muted { color: var(--text-tertiary); font-size: 11px; }
.more { margin: 8px 0 0; font-size: 10px; color: var(--text-tertiary); }
.note { margin: 0; font-size: 10px; line-height: 1.6; color: var(--text-tertiary); }
.error { padding: 8px 10px; border: 1px solid var(--color-danger, #d05050); border-radius: var(--radius-sm); color: var(--color-danger, #d05050); font-size: 11px; }
@media (max-width: 980px) {
  .columns { grid-template-columns: 1fr; }
}
</style>
