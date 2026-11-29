<script setup lang="ts">
import { computed, ref } from 'vue'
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
const factLimit = ref(5)
const hypothesisLimit = ref(4)
const unknownLimit = ref(4)
const facts = computed(() => (props.snapshot?.facts ?? []).slice(0, factLimit.value))
const hypotheses = computed(() => (props.snapshot?.hypotheses ?? []).slice(0, hypothesisLimit.value))
const unknowns = computed(() => (props.snapshot?.unknowns ?? []).slice(0, unknownLimit.value))
const factTotal = computed(() => props.snapshot?.facts.length ?? 0)
const hypothesisTotal = computed(() => props.snapshot?.hypotheses.length ?? 0)
const unknownTotal = computed(() => props.snapshot?.unknowns.length ?? 0)
const moreFacts = computed(() => Math.max(0, factTotal.value - facts.value.length))
const moreHypotheses = computed(() => Math.max(0, hypothesisTotal.value - hypotheses.value.length))
const moreUnknowns = computed(() => Math.max(0, unknownTotal.value - unknowns.value.length))
const summaryItems = computed(() => {
  const counts = props.snapshot?.counts
  if (!counts) return []
  return [
    { label: '已验证小节', value: counts.verified_sections },
    { label: '已验证方法', value: counts.verified_methods },
    { label: '已学方法', value: counts.learned_methods },
    { label: '观察困难', value: counts.observed_difficulty, alert: true },
    { label: '待独立验证', value: counts.pending_verification },
    { label: '未知小节', value: counts.unknown_sections },
  ]
})

function showMoreFacts() { factLimit.value += 10 }
function showMoreHypotheses() { hypothesisLimit.value += 6 }
function showMoreUnknowns() { unknownLimit.value += 4 }
</script>

<template>
  <section class="aly-panel evidence-panel" aria-label="学情证据分区">
    <header class="panel-head">
      <div>
        <p class="eyebrow mono">证据快照</p>
        <h3>事实、观察与未知</h3>
        <p class="sub">事实只来自本人已落库记录；观察假设不是掌握度结论。</p>
      </div>
      <button class="aly-btn-ghost" type="button" :disabled="loading" @click="emit('retry')">
        {{ loading ? '读取中…' : '刷新证据' }}
      </button>
    </header>

    <p v-if="error" class="error">{{ error }}</p>
    <div v-else-if="!snapshot" class="muted">暂无证据快照。</div>
    <template v-else>
      <!-- 证据结构：一条横向指标带，先看哪里多、哪里空 -->
      <div class="evidence-summary">
        <div
          v-for="item in summaryItems"
          :key="item.label"
          class="summary-item"
          :class="{ alert: item.alert }"
        >
          <span>{{ item.label }}</span>
          <strong class="mono">{{ item.value }}</strong>
        </div>
      </div>

      <div class="columns">
        <div class="column">
          <h4>事实 <span class="col-count mono">{{ factTotal }}</span></h4>
          <ul>
            <li v-for="fact in facts" :key="fact.kind + fact.ref">
              <span class="tag fact">{{ factLabels[fact.kind] ?? fact.kind }}</span>
              <span class="label">{{ fact.label }}</span>
              <span v-if="fact.detail" class="detail">{{ fact.detail }}</span>
              <span v-if="fact.count > 1" class="count">×{{ fact.count }}</span>
            </li>
            <li v-if="!facts.length" class="empty">暂无已落库事实。</li>
          </ul>
          <button v-if="moreFacts" class="more-btn" type="button" @click="showMoreFacts">
            显示更多（剩余 {{ moreFacts }}）
          </button>
        </div>

        <div class="column">
          <h4>观察假设 <span class="col-count mono">{{ hypothesisTotal }}</span></h4>
          <ul class="hypothesis-list">
            <li
              v-for="item in hypotheses"
              :key="item.id"
              class="hypothesis-item"
              :title="`${item.claim}\n${item.basis}`"
            >
              <div class="hypothesis-meta">
                <span class="tag hypothesis">{{ item.status === 'observed' ? '观察' : '证据不足' }}</span>
                <span class="confidence">置信度 {{ confidenceLabels[item.confidence] }}</span>
              </div>
              <p class="hypothesis-claim">{{ item.claim }}</p>
              <p class="hypothesis-basis">{{ item.basis }}</p>
            </li>
            <li v-if="!hypotheses.length" class="empty">暂无观察假设。</li>
          </ul>
          <button v-if="moreHypotheses" class="more-btn" type="button" @click="showMoreHypotheses">
            显示更多（剩余 {{ moreHypotheses }}）
          </button>
        </div>

        <div class="column">
          <h4>未知 <span class="col-count mono">{{ unknownTotal }}</span></h4>
          <ul>
            <li v-for="item in unknowns" :key="item.section_uid">
              <span class="tag unknown">无记录</span>
              <span class="label">{{ item.section_name }}</span>
              <span class="detail">{{ item.reason }}</span>
            </li>
            <li v-if="!unknowns.length" class="empty">没有未知小节。</li>
          </ul>
          <button v-if="moreUnknowns" class="more-btn" type="button" @click="showMoreUnknowns">
            显示更多（剩余 {{ moreUnknowns }}）
          </button>
        </div>
      </div>

      <DiagnosticPracticePanel :course-id="snapshot.course_id"
        :checks="snapshot.diagnostics ?? []" :topic-query="topicQuery" allow-catalog />
      <p class="note">{{ snapshot.note }}</p>
    </template>
  </section>
</template>

<style scoped lang="scss">
.evidence-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.panel-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
  flex-wrap: wrap;
}

.eyebrow {
  margin: 0 0 3px;
  font-size: 10px;
  color: var(--text-tertiary);
  letter-spacing: 0.05em;
}

h3 {
  margin: 0;
  font-size: 15px;
  color: var(--text-primary);
}

.sub {
  margin: 4px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

/* 证据结构指标带 */
.evidence-summary {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  background: var(--bg-container);
  overflow: hidden;
}

.summary-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px;
  border-left: 1px solid var(--bg-divider);

  &:first-child {
    border-left: 0;
  }

  span {
    color: var(--text-tertiary);
    font-size: 9px;
    white-space: nowrap;
  }

  strong {
    color: var(--text-primary);
    font-size: 18px;
    line-height: 1.1;
  }

  &.alert strong {
    color: var(--orange);
  }
}

/* 三栏证据：用分隔线代替三张内嵌卡片 */
.columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr) minmax(0, 0.8fr);
  gap: 0;
}

.column {
  min-width: 0;
  padding: 0 16px;
  border-left: 1px solid var(--bg-divider);

  &:first-child {
    padding-left: 0;
    border-left: 0;
  }

  &:last-child {
    padding-right: 0;
  }
}

.column h4 {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0 0 7px;
  font-size: 12px;
  color: var(--text-primary);
}

.col-count {
  color: var(--text-tertiary);
  font-size: 9px;
  font-weight: 400;
}

.column ul {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.column li {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 11px;
  line-height: 1.5;
}

.tag {
  align-self: flex-start;
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 9px;
  border: 1px solid var(--bg-divider);
}

.tag.fact {
  color: var(--green, #2f9e6f);
}

.tag.hypothesis {
  color: var(--orange, #d08a2e);
}

.tag.unknown {
  color: var(--text-tertiary);
}

.label {
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}

.detail {
  color: var(--text-tertiary);
  overflow-wrap: anywhere;
}

.count {
  color: var(--text-tertiary);
  font-size: 10px;
}

.hypothesis-list {
  gap: 8px;
}

.hypothesis-item {
  padding-bottom: 8px;
  border-bottom: 1px dashed var(--bg-divider);

  &:last-child {
    padding-bottom: 0;
    border-bottom: 0;
  }
}

.hypothesis-meta {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
}

.confidence {
  color: var(--text-tertiary);
  font-size: 9px;
}

.hypothesis-claim {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 0;
  color: var(--text-primary);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.55;
}

.hypothesis-basis {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 0;
  color: var(--text-tertiary);
  font-size: 10.5px;
  line-height: 1.55;
}

.more-btn {
  align-self: flex-start;
  padding: 2px 0;
  border: 0;
  background: transparent;
  color: var(--color-primary);
  font-family: var(--font-sans);
  font-size: 10px;
  cursor: pointer;

  &:hover {
    text-decoration: underline;
    text-underline-offset: 2px;
  }
}

.empty,
.muted {
  color: var(--text-tertiary);
  font-size: 11px;
}

.note {
  margin: 0;
  font-size: 10px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.error {
  padding: 8px 10px;
  border: 1px solid var(--color-danger, #d05050);
  border-radius: var(--radius-sm);
  color: var(--color-danger, #d05050);
  font-size: 11px;
}

@media (max-width: 980px) {
  .evidence-summary {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .summary-item:nth-child(4) {
    border-left: 0;
  }

  .summary-item:nth-child(n + 4) {
    border-top: 1px solid var(--bg-divider);
  }

  .columns {
    grid-template-columns: 1fr;
  }

  .column {
    padding: 14px 0;
    border-left: 0;
    border-top: 1px solid var(--bg-divider);

    &:first-child {
      padding-top: 0;
      border-top: 0;
    }
  }
}

@media (max-width: 520px) {
  .evidence-summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .summary-item:nth-child(3),
  .summary-item:nth-child(5) {
    border-left: 0;
  }

  .summary-item:nth-child(n + 3) {
    border-top: 1px solid var(--bg-divider);
  }
}
</style>
