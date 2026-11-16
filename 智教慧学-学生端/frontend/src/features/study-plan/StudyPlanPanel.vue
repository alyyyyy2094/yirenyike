<script setup lang="ts">
import { computed, reactive, watch } from 'vue'
import type {
  CourseStatus, StudyPlanHistoryItem, StudyPlanRead, StudyPlanStep,
} from '@/api/studyPlan'
import {
  actionLabels, formatDate, planStatusLabels, scheduleTone, stepReadinessText,
  weeklyMinutesLabel,
} from './model'

const props = defineProps<{
  status: CourseStatus | null
  plan: StudyPlanRead | null
  history?: StudyPlanHistoryItem[]
  loading?: boolean
  generating?: boolean
  confirming?: boolean
  ending?: boolean
  error?: string
}>()
const emit = defineEmits<{
  generate: [payload: { goal: string; weeklyMinutes: number; deadline: string | null }]
  confirm: []
  archive: []
  end: []
  step: [step: StudyPlanStep]
  retry: []
}>()

const form = reactive({
  goal: '',
  weeklyMinutes: 120,
  deadline: '',
})
watch(() => props.plan, plan => {
  if (!plan) return
  form.goal = plan.goal_text || ''
  form.weeklyMinutes = plan.weekly_minutes || 120
  form.deadline = plan.deadline || ''
}, { immediate: true })

const draft = computed(() => props.plan?.status === 'draft' ? props.plan : null)
const active = computed(() => props.plan?.status === 'active' ? props.plan : null)
const shown = computed(() => active.value ?? draft.value)
const nextStepId = computed(() => shown.value?.next_step?.id ?? null)
const weekly = computed(() => shown.value?.this_week ?? [])
const later = computed(() => shown.value?.later ?? [])
const hasRecords = computed(() => Boolean(props.status?.learner.has_records))
const historyItems = computed(() => props.history ?? [])
const scheduleBadge = computed(() => {
  const onTime = shown.value?.schedule?.on_time
  if (onTime == null) return '未设期限'
  return onTime ? '预计在期限内' : '预计会超期'
})

function submit() {
  emit('generate', {
    goal: form.goal.trim(),
    weeklyMinutes: form.weeklyMinutes,
    deadline: form.deadline || null,
  })
}
function stepAction(step: StudyPlanStep): string {
  if (step.completed) return '已通过'
  if (!active.value) return '确认后开始'
  return actionLabels[step.action]
}
function stepClass(step: StudyPlanStep) {
  return {
    'step-next': step.id === nextStepId.value,
    'step-done': step.completed,
    'step-unavailable': !step.available,
  }
}
</script>

<template>
  <section class="aly-panel study-plan" aria-label="学习路线">
    <div class="plan-head">
      <div>
        <p class="plan-eyebrow mono">学习路线</p>
        <h2 class="plan-title">
          {{ active ? '当前已确认路线' : draft ? '学习路线草案' : '根据学情生成学习路线' }}
        </h2>
      </div>
      <div class="plan-meta">
        <span v-if="shown" class="aly-badge" :class="active ? 'aly-badge-green' : 'aly-badge-accent'">
          {{ planStatusLabels[shown.status] }}
        </span>
        <span v-if="shown?.plan_version" class="aly-badge">版本 {{ shown.plan_version }}</span>
        <router-link class="aly-btn-ghost" to="/student/plan?view=plans">旧版已有计划</router-link>
      </div>
    </div>

    <div v-if="error" class="plan-error" role="alert">
      <p>{{ error }}</p>
      <button class="aly-btn-ghost" @click="emit('retry')">重新读取</button>
    </div>

    <div v-if="!shown" class="plan-form">
      <p class="plan-intro">
        计划只提供章节/小节导航，不创建专属任务。确认后从路线进入对话工作台，
        阅读、练习、独立验证和掌握度仍按现有学习记录更新。
      </p>
      <label class="field">
        <span class="field-label">这次想学什么（可选）</span>
        <input v-model="form.goal" maxlength="400" class="field-input"
          placeholder="例如：这周先把图学完；或只安排第 6 章" />
      </label>
      <div class="form-row">
        <label class="field">
          <span class="field-label">每周可用时间</span>
          <select v-model.number="form.weeklyMinutes" class="field-input">
            <option :value="60">每周约 1 小时</option>
            <option :value="120">每周约 2 小时</option>
            <option :value="180">每周约 3 小时</option>
            <option :value="240">每周约 4 小时</option>
            <option :value="300">每周约 5 小时</option>
          </select>
        </label>
        <label class="field">
          <span class="field-label">期限（可选）</span>
          <input v-model="form.deadline" type="date" class="field-input" />
        </label>
      </div>
      <div class="plan-actions">
        <button class="aly-btn" :disabled="generating || loading" @click="submit">
          {{ generating ? '正在生成路线草案…' : '生成学习路线草案' }}
        </button>
        <span v-if="!hasRecords" class="plan-note">当前没有作答记录，会按章节顺序给出起步路线。</span>
      </div>
    </div>

    <template v-else>
      <p v-if="shown.summary" class="plan-summary">{{ shown.summary }}</p>
      <p v-if="shown.rationale" class="plan-rationale">{{ shown.rationale }}</p>
      <div v-if="shown.evidence_changed" class="plan-stale" role="status">
        <p>学情已有更新：进展会按新证据重算；要调整推荐顺序，请按新学情重新生成草案。</p>
        <button class="aly-btn-ghost" :disabled="generating" @click="submit">
          {{ generating ? '正在生成…' : '按新学情重新生成草案' }}
        </button>
      </div>
      <div class="plan-stats">
        <span class="plan-stat"><strong class="mono">{{ shown.progress.completed }}</strong> 已完成</span>
        <span class="plan-stat"><strong class="mono">{{ shown.progress.in_progress }}</strong> 进行中</span>
        <span class="plan-stat"><strong class="mono">{{ shown.progress.pending }}</strong> 待推进</span>
        <span class="plan-stat">{{ weeklyMinutesLabel(shown.weekly_minutes) }}</span>
      </div>
      <p v-if="shown.message" class="plan-message">{{ shown.message }}</p>

      <div v-if="shown.schedule" class="schedule-block">
        <div class="schedule-head">
          <h3>期限推算</h3>
          <span class="aly-badge" :class="`tone-${scheduleTone(shown.schedule.on_time)}`">
            {{ scheduleBadge }}
          </span>
        </div>
        <p class="schedule-note">{{ shown.schedule.note }}</p>
        <div class="schedule-stats mono">
          <span>剩余 {{ shown.schedule.remaining_steps }} 步</span>
          <span>{{ shown.schedule.remaining_minutes }} 分钟</span>
          <span>{{ shown.schedule.weeks_needed }} 周</span>
          <span>预计 {{ formatDate(shown.schedule.estimated_finish_date) }}</span>
          <span>期限 {{ formatDate(shown.deadline) }}</span>
        </div>
        <div v-if="shown.schedule.weeks.length" class="schedule-weeks">
          <span v-for="week in shown.schedule.weeks" :key="week.week" class="schedule-week">
            第 {{ week.week }} 周 · {{ week.minutes }} 分钟
            <em v-if="week.focus.length">{{ week.focus[0] }}</em>
          </span>
        </div>
      </div>

      <div v-if="weekly.length" class="step-block">
        <div class="step-block-head">
          <h3>本周建议</h3>
          <span class="step-block-note">按当前路线顺序，合计约 {{ weekly.reduce((sum, step) => sum + step.estimated_minutes, 0) }} 分钟</span>
        </div>
        <ol class="step-list">
          <li v-for="step in weekly" :key="step.id" class="step-item" :class="stepClass(step)">
            <span class="step-order mono">{{ step.position }}</span>
            <div class="step-main">
              <p class="step-title">
                <span v-if="step.id === nextStepId" class="step-next-tag">下一步</span>
                {{ step.chapter_name }} · {{ step.section_name }}
              </p>
              <p class="step-reason">{{ stepReadinessText(step) }}</p>
              <p class="step-meta">
                {{ step.reason_text }} · 约 {{ step.estimated_minutes }} 分钟
              </p>
            </div>
            <button class="aly-btn-ghost step-action" :disabled="!step.available || step.completed || !active"
              @click="emit('step', step)">
              {{ stepAction(step) }}
            </button>
          </li>
        </ol>
        <p v-if="draft" class="plan-note">草案只用于预览；确认后才会成为当前路线并开放进入工作台。</p>
      </div>

      <details v-if="later.length" class="later-block">
        <summary>后续 {{ later.length }} 步</summary>
        <ol class="step-list">
          <li v-for="step in later" :key="step.id" class="step-item" :class="stepClass(step)">
            <span class="step-order mono">{{ step.position }}</span>
            <div class="step-main">
              <p class="step-title">{{ step.chapter_name }} · {{ step.section_name }}</p>
              <p class="step-reason">{{ stepReadinessText(step) }}</p>
            </div>
            <button class="aly-btn-ghost step-action" :disabled="!step.available || step.completed || !active"
              @click="emit('step', step)">
              {{ stepAction(step) }}
            </button>
          </li>
        </ol>
      </details>

      <div class="plan-actions">
        <template v-if="draft">
          <button class="aly-btn" :disabled="confirming" @click="emit('confirm')">
            {{ confirming ? '正在确认…' : '确认这条路线' }}
          </button>
          <button class="aly-btn-ghost" :disabled="confirming" @click="emit('archive')">放弃草案</button>
        </template>
        <button v-else class="aly-btn-ghost" :disabled="generating" @click="submit">
          {{ generating ? '正在生成…' : '按当前学情重新生成草案' }}
        </button>
        <button v-if="active" class="aly-btn-ghost plan-end" :disabled="ending" @click="emit('end')">
          {{ ending ? '正在结束…' : '结束当前路线' }}
        </button>
      </div>

      <details v-if="historyItems.length" class="history-block">
        <summary>路线版本历史（{{ historyItems.length }}）</summary>
        <ul class="history-list">
          <li v-for="item in historyItems" :key="item.plan_id" class="history-item">
            <div class="history-head">
              <span class="history-version mono">
                {{ item.plan_version ? `版本 ${item.plan_version}` : '草案' }}
              </span>
              <span class="aly-badge" :class="item.status === 'active' ? 'aly-badge-green' : ''">
                {{ planStatusLabels[item.status] }}
              </span>
              <span class="history-date mono">{{ formatDate(item.confirmed_at || item.created_at) }}</span>
            </div>
            <p class="history-meta">
              {{ item.completed_count }}/{{ item.step_count }} 步已完成
              · {{ weeklyMinutesLabel(item.weekly_minutes) }}
              <template v-if="item.goal_text"> · 目标：{{ item.goal_text }}</template>
            </p>
            <p class="history-diff">{{ item.diff.summary }}</p>
            <div v-if="item.diff.added.length || item.diff.removed.length" class="diff-chips">
              <span v-for="name in item.diff.added.slice(0, 3)" :key="`add-${name}`" class="diff-chip diff-add">
                + {{ name }}
              </span>
              <span v-for="name in item.diff.removed.slice(0, 3)" :key="`del-${name}`" class="diff-chip diff-remove">
                − {{ name }}
              </span>
            </div>
          </li>
        </ul>
      </details>
    </template>
  </section>
</template>

<style scoped lang="scss">
.study-plan { display: flex; flex-direction: column; gap: 14px; }
.plan-head { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: flex-start; }
.plan-eyebrow { margin: 0 0 4px; font-size: 11px; color: var(--text-tertiary); letter-spacing: .04em; }
.plan-title { margin: 0; font-size: 15px; font-weight: 700; color: var(--text-primary); }
.plan-meta { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.plan-intro, .plan-summary, .plan-rationale, .plan-message { margin: 0; font-size: 12px; line-height: 1.7; color: var(--text-secondary); }
.plan-rationale { color: var(--text-tertiary); }
.plan-error { border: 1px solid var(--accent-border); background: var(--accent-soft); border-radius: var(--radius-sm); padding: 10px 12px; font-size: 12px; }
.plan-form { display: flex; flex-direction: column; gap: 12px; }
.field { display: flex; flex-direction: column; gap: 6px; flex: 1; min-width: 180px; }
.field-label { font-size: 11px; font-weight: 600; color: var(--text-secondary); }
.field-input { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 8px 10px; background: var(--bg-content); color: var(--text-primary); font: inherit; font-size: 12px; }
.form-row { display: flex; gap: 12px; flex-wrap: wrap; }
.plan-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.plan-note { font-size: 11px; color: var(--text-tertiary); }
.plan-stale { padding: 8px 10px; border-radius: var(--radius-sm); background: rgba(230, 145, 56, .10); color: var(--orange); font-size: 11px; line-height: 1.6; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.plan-stale p { margin: 0; }
.plan-stats { display: flex; gap: 14px; flex-wrap: wrap; font-size: 11px; color: var(--text-secondary); }
.plan-stat { display: inline-flex; align-items: baseline; gap: 4px; }
.plan-stat strong { font-size: 18px; color: var(--text-primary); }
.step-block, .later-block { display: flex; flex-direction: column; gap: 8px; }
.step-block-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.step-block-head h3 { margin: 0; font-size: 13px; color: var(--text-primary); }
.step-block-note { font-size: 10px; color: var(--text-tertiary); }
.later-block summary { cursor: pointer; font-size: 12px; color: var(--text-secondary); padding: 6px 0; }
.step-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.step-item { display: flex; gap: 10px; align-items: flex-start; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 10px 12px; }
.step-item.step-next { border-color: var(--accent-border); background: var(--accent-soft); }
.step-item.step-done { opacity: .72; }
.step-item.step-unavailable { border-style: dashed; opacity: .7; }
.step-order { width: 22px; height: 22px; border-radius: 50%; background: var(--bg-content); color: var(--text-secondary); display: inline-flex; align-items: center; justify-content: center; font-size: 10px; font-weight: 700; flex-shrink: 0; }
.step-main { flex: 1; min-width: 0; }
.step-title { margin: 0; font-size: 13px; font-weight: 700; color: var(--text-primary); }
.step-next-tag { display: inline-block; margin-right: 6px; padding: 1px 7px; border-radius: 999px; background: var(--color-primary); color: #fff; font-size: 9px; font-weight: 700; }
.step-reason { margin: 3px 0 0; font-size: 12px; color: var(--text-secondary); line-height: 1.6; }
.step-meta { margin: 3px 0 0; font-size: 10px; color: var(--text-tertiary); line-height: 1.5; }
.step-action { flex-shrink: 0; }
.schedule-block { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 10px 12px; display: flex; flex-direction: column; gap: 8px; background: var(--bg-content); }
.schedule-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.schedule-head h3 { margin: 0; font-size: 12px; color: var(--text-primary); }
.schedule-note { margin: 0; font-size: 11px; line-height: 1.7; color: var(--text-secondary); }
.schedule-stats { display: flex; gap: 10px; flex-wrap: wrap; font-size: 10px; color: var(--text-tertiary); }
.schedule-weeks { display: flex; gap: 6px; flex-wrap: wrap; }
.schedule-week { font-size: 10px; padding: 3px 8px; border-radius: 999px; background: var(--accent-soft); color: var(--color-primary); }
.schedule-week em { font-style: normal; color: var(--text-tertiary); }
.plan-end { color: var(--orange); border-color: rgba(230, 145, 56, .35); }
.history-block { border-top: 1px dashed var(--bg-divider); padding-top: 8px; }
.history-block summary { cursor: pointer; font-size: 12px; color: var(--text-secondary); padding: 4px 0; }
.history-list { list-style: none; margin: 6px 0 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.history-item { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 8px 10px; display: flex; flex-direction: column; gap: 4px; }
.history-head { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.history-version { font-size: 11px; font-weight: 700; color: var(--text-primary); }
.history-date { margin-left: auto; font-size: 10px; color: var(--text-tertiary); }
.history-meta { margin: 0; font-size: 10px; line-height: 1.6; color: var(--text-tertiary); }
.history-diff { margin: 0; font-size: 11px; color: var(--text-secondary); }
.diff-chips { display: flex; gap: 4px; flex-wrap: wrap; }
.diff-chip { font-size: 9px; padding: 1px 6px; border-radius: 999px; }
.diff-add { background: rgba(47, 158, 117, .12); color: var(--green, #2f9e75); }
.diff-remove { background: rgba(230, 145, 56, .12); color: var(--orange); }
@media (max-width: 700px) {
  .plan-head { flex-direction: column; }
  .step-item { flex-wrap: wrap; }
  .step-action { width: 100%; }
  .plan-actions { flex-direction: column; align-items: stretch; }
  .history-date { margin-left: 0; }
}
</style>
