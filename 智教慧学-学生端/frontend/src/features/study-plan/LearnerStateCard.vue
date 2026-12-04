<script setup lang="ts">
import { computed } from 'vue'
import type { LearnerStateSnapshot } from '@/api/personalization'
import { masteryBandLabels } from './model'
import { masteryScore } from '@/utils/mastery'

const props = defineProps<{
  state: LearnerStateSnapshot | null
  loading?: boolean
  error?: string
}>()

const weakNodes = computed(() => (props.state?.weak_nodes ?? []).slice(0, 5))
const weaknesses = computed(() => (props.state?.weaknesses ?? []).slice(0, 4))
const misconceptions = computed(() => (props.state?.misconceptions ?? []).slice(0, 3))
const stuckPoints = computed(() => (props.state?.stuck_points ?? []).slice(0, 3))
const reviewItems = computed(() => (props.state?.review_due_items ?? []).slice(0, 3))
const hint = computed(() => props.state?.hint_dependence ?? null)
const engagement = computed(() => props.state?.engagement ?? null)

function bandLabel(value: string) {
  return masteryBandLabels[value as keyof typeof masteryBandLabels] ?? value
}

function severityLabel(value: string) {
  return { high: '高', medium: '中', low: '低' }[value] ?? value
}

function percent(value: number | null | undefined) {
  return value == null ? '—' : `${Math.round(value * 100)}%`
}
</script>

<template>
  <section class="learner-state" aria-label="我的学习状态">
    <p v-if="loading && !state" class="state-muted">正在读取学生卡…</p>
    <p v-else-if="error" class="state-error" role="alert">{{ error }}</p>
    <p v-else-if="!state || state.status === 'rejected'" class="state-muted">
      {{ state?.message || '当前课程暂时不能生成学生卡。' }}
    </p>
    <p v-else-if="!state.personalization_enabled" class="state-muted">
      个性化已关闭，暂不读取本人学习记录。
    </p>

    <template v-else>
      <div class="state-metrics">
        <span><strong>{{ weakNodes.length }}</strong> 薄弱知识点</span>
        <span><strong>{{ weaknesses.length }}</strong> 待补/待验证</span>
        <span><strong>{{ state.review_due_total }}</strong> 到期复习</span>
        <span v-if="hint?.assisted_rate != null">
          受助作答 <strong>{{ percent(hint.assisted_rate) }}</strong>
        </span>
      </div>

      <div v-if="weakNodes.length" class="state-group">
        <h4>最需要关注</h4>
        <div class="state-chips">
          <span v-for="node in weakNodes" :key="`${node.section_uid}:${node.node_name}`" class="state-chip">
            {{ node.node_name }}
            <small>{{ bandLabel(node.mastery_band) }} · {{ masteryScore(node.mastery_degree) }}</small>
          </span>
        </div>
      </div>

      <div v-if="weaknesses.length" class="state-group">
        <h4>待补与待验证</h4>
        <article v-for="item in weaknesses" :key="item.weakness_id" class="state-item">
          <div class="state-item-head">
            <span class="state-badge" :class="item.status">{{ item.status === 'active' ? '待补' : '待验证' }}</span>
            <strong>{{ item.claim }}</strong>
            <span class="state-severity">优先级 {{ severityLabel(item.severity) }}</span>
          </div>
          <p v-if="item.basis">{{ item.basis }}</p>
          <div class="state-meta">
            <span>{{ item.section_name }}</span>
            <span v-if="item.method_label">· {{ item.method_label }}</span>
            <span>证据 {{ item.evidence_refs.length }} 条</span>
            <span v-if="item.first_seen">首次 {{ item.first_seen.slice(0, 10) }}</span>
            <span v-if="item.last_seen">最近 {{ item.last_seen.slice(0, 10) }}</span>
            <span>下一步：{{ item.next_probe }}</span>
          </div>
        </article>
      </div>

      <div v-if="misconceptions.length" class="state-group">
        <h4>可能的误区</h4>
        <article v-for="item in misconceptions" :key="item.id" class="state-item">
          <div class="state-item-head">
            <span class="state-badge active">误区</span>
            <strong>{{ item.description }}</strong>
          </div>
          <p v-if="item.suggestion">{{ item.suggestion }}</p>
          <div class="state-meta">
            <span v-if="item.node_name">{{ item.node_name }}</span>
            <span v-if="item.question_type">· {{ item.question_type }}</span>
          </div>
        </article>
      </div>

      <div v-if="stuckPoints.length" class="state-group">
        <h4>卡点</h4>
        <div class="state-chips">
          <span v-for="item in stuckPoints" :key="item.id" class="state-chip">
            {{ item.description }}
            <small>{{ item.section_name }}</small>
          </span>
        </div>
      </div>

      <div v-if="reviewItems.length" class="state-group">
        <h4>到期复习</h4>
        <div class="state-chips">
          <span v-for="item in reviewItems" :key="item.id" class="state-chip">
            {{ item.node_name || item.question_stem || '复习项' }}
            <small>逾期 {{ item.overdue_days }} 天</small>
          </span>
        </div>
      </div>

      <p v-if="hint" class="state-note">{{ hint.note }}</p>
      <p v-if="engagement" class="state-note">
        近 7 天：进行中 {{ engagement.active_runs }} 个任务，暂停 {{ engagement.paused_runs }} 个，完成 {{ engagement.completed_runs_7d }} 个。
      </p>
      <p class="state-note">{{ state.note }}</p>
    </template>
  </section>
</template>

<style scoped lang="scss">
.learner-state { display: flex; flex-direction: column; gap: 10px; }
.state-metrics { display: flex; flex-wrap: wrap; gap: 8px; }
.state-metrics span { padding: 4px 8px; border: 1px solid var(--bg-divider); border-radius: 999px; font-size: 11px; color: var(--text-secondary); }
.state-metrics strong { color: var(--text-primary); }
.state-group { display: flex; flex-direction: column; gap: 6px; }
.state-group h4 { margin: 0; font-size: 12px; color: var(--text-primary); }
.state-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.state-chip { display: inline-flex; flex-direction: column; gap: 2px; padding: 6px 9px; border-radius: 8px; background: var(--bg-secondary); font-size: 11px; color: var(--text-secondary); }
.state-chip small { font-size: 10px; color: var(--text-tertiary); }
.state-item { padding: 8px 10px; border: 1px solid var(--bg-divider); border-radius: 8px; background: var(--bg-secondary); }
.state-item-head { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; font-size: 12px; }
.state-item-head strong { color: var(--text-primary); font-weight: 600; }
.state-item p { margin: 4px 0 0; font-size: 11px; line-height: 1.6; color: var(--text-secondary); }
.state-badge { padding: 2px 6px; border-radius: 999px; font-size: 10px; background: var(--bg-content); color: var(--text-secondary); }
.state-badge.active { color: var(--red); }
.state-badge.pending { color: var(--orange); }
.state-severity { font-size: 10px; color: var(--text-tertiary); }
.state-meta { display: flex; flex-wrap: wrap; gap: 6px 10px; margin-top: 4px; font-size: 10px; color: var(--text-tertiary); }
.state-note, .state-muted { margin: 0; font-size: 11px; line-height: 1.6; color: var(--text-tertiary); }
.state-error { margin: 0; font-size: 11px; color: var(--red); }
</style>
