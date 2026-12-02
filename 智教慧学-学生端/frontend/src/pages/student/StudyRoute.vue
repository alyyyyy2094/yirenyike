<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowRight, CheckCircle2, History, RefreshCw, Route, SlidersHorizontal,
} from 'lucide-vue-next'
import PlanAdjustDrawer from '@/features/study-plan/PlanAdjustDrawer.vue'
import PlanDetailDrawer from '@/features/study-plan/PlanDetailDrawer.vue'
import RouteHistoryDrawer from '@/features/study-plan/RouteHistoryDrawer.vue'
import {
  actionLabels, formatDate, formatCapturedAt, planStatusLabels, planStepTitle,
  stepReasonText, weeklyMinutesLabel,
} from '@/features/study-plan/model'
import { useStudyPlan } from '@/features/study-plan/useStudyPlan'
import type { StudyPlanStep } from '@/api/studyPlan'

const {
  router, courses, courseId, visiblePlan, activePlan, history,
  coursesLoading, planLoading, planError, generating, confirming,
  proposal, proposalLoading, proposalError,
  loadCourses, loadPlan, loadHistory, loadProposal, generateDraft, confirmPlan,
  archiveDraft, endPlan: endCurrentPlan, openPlanStep,
} = useStudyPlan()

const form = reactive({ goal: '', weeklyMinutes: 120, deadline: '' })
const ending = ref(false)
const showAdjust = ref(false)
const showDetail = ref(false)
const showHistory = ref(false)

const plan = computed(() => visiblePlan.value)
const pageLoading = computed(() =>
  (coursesLoading.value && !courses.value.length) || (planLoading.value && !plan.value))
const isDraft = computed(() => plan.value?.status === 'draft')
const nextStep = computed(() => plan.value?.next_step ?? null)
const weekly = computed(() => plan.value?.this_week ?? [])
const later = computed(() => plan.value?.later ?? [])
const weeklyMinutes = computed(() =>
  weekly.value.reduce((sum, step) => sum + step.estimated_minutes, 0))
const progressPercent = computed(() => {
  const total = plan.value?.progress.total ?? 0
  return total ? Math.round(((plan.value?.progress.completed ?? 0) / total) * 100) : 0
})
const scheduleLine = computed(() => {
  const current = plan.value
  if (!current) return ''
  const parts = [weeklyMinutesLabel(current.weekly_minutes)]
  if (current.schedule?.estimated_finish_date) {
    parts.push(`预计 ${formatDate(current.schedule.estimated_finish_date)} 完成`)
  }
  if (current.schedule?.on_time === true) parts.push('在期限内')
  else if (current.schedule?.on_time === false) parts.push('预计会超期')
  else if (current.deadline) parts.push(`期限 ${formatDate(current.deadline)}`)
  return parts.join(' · ')
})
const evidenceText = computed(() => plan.value?.evidence_captured_at
  ? `依据学情更新于 ${formatCapturedAt(plan.value.evidence_captured_at)}`
  : '依据生成时的学情快照')
const nextActionLabel = computed(() => {
  if (!nextStep.value) return '查看路线'
  if (isDraft.value || !activePlan.value) return '确认路线后开始'
  return actionLabels[nextStep.value.action]
})

watch(() => plan.value, value => {
  if (!value) return
  form.goal = value.goal_text || ''
  form.weeklyMinutes = value.weekly_minutes || 120
  form.deadline = value.deadline || ''
}, { immediate: true })

function stepAction(step: StudyPlanStep): string {
  if (step.completed) return '已通过'
  if (isDraft.value || !activePlan.value) return '确认后开始'
  return actionLabels[step.action]
}

function stepClass(step: StudyPlanStep) {
  return {
    'step-next': step.id === nextStep.value?.id,
    'step-done': step.completed,
    'step-unavailable': !step.available,
  }
}

function openStep(step: StudyPlanStep) {
  if (!plan.value || isDraft.value || !activePlan.value || step.completed || !step.available) return
  openPlanStep(plan.value, step.id)
}

async function generate() {
  const result = await generateDraft(form.goal.trim(), form.weeklyMinutes, form.deadline || null)
  if (result) ElMessage.success('已生成学习路线草案，请核对后确认。')
}

async function regenerate() {
  const current = plan.value
  if (!current || generating.value) return
  const result = await generateDraft(
    current.goal_text || '按当前证据复习薄弱小节',
    current.weekly_minutes,
    current.deadline,
  )
  if (result) {
    showAdjust.value = false
    ElMessage.success('已按当前证据生成新草案，请核对后确认。')
  }
}

async function confirm() {
  const result = await confirmPlan()
  if (result) ElMessage.success('学习路线已确认；可以从下一步进入对话工作台。')
}

async function archive() {
  const result = await archiveDraft()
  if (result) ElMessage.success('草案已归档，当前学习路线不受影响。')
}

async function endPlan() {
  const current = activePlan.value
  if (!current || ending.value) return
  try {
    await ElMessageBox.confirm(
      '结束后当前路线会保留在版本历史中，首页不再把它作为当前路线。确定结束吗？',
      '结束当前路线',
      { confirmButtonText: '结束路线', cancelButtonText: '保留', type: 'warning' },
    )
  } catch {
    return
  }
  ending.value = true
  try {
    const result = await endCurrentPlan(current)
    if (result) ElMessage.success('当前路线已结束，可在版本历史中查看。')
  } finally {
    ending.value = false
  }
}

function openAdjust() {
  showAdjust.value = true
  if (!proposal.value) void loadProposal()
}

function openDetail() {
  showDetail.value = true
}

function openContract() {
  showDetail.value = false
  void router.push({ path: '/student/evidence', query: { tab: 'contract' } })
}

function openHistory() {
  showHistory.value = true
  void loadHistory()
}

async function refresh() {
  await loadPlan()
}

function onCourseChange() {
  showAdjust.value = false
  showHistory.value = false
  void refresh()
}

onMounted(async () => {
  await loadCourses()
  if (courseId.value) await loadPlan()
})
</script>

<template>
  <div class="aly-page dotgrid route-page">
    <div class="aly-container route-shell">
      <header class="route-topbar">
        <div class="topbar-title">
          <p class="topbar-eyebrow mono">学习导航</p>
          <h1>学习路线</h1>
        </div>
        <div class="topbar-actions">
          <label v-if="courses.length" class="course-select">
            <span>课程</span>
            <select v-model="courseId" @change="onCourseChange">
              <option v-for="course in courses" :key="course.course_id" :value="course.course_id">
                {{ course.course_name }}
              </option>
            </select>
          </label>
          <button class="aly-btn-ghost" type="button" :disabled="coursesLoading || planLoading" @click="refresh">
            <RefreshCw :size="14" /> {{ coursesLoading || planLoading ? '刷新中…' : '刷新' }}
          </button>
          <router-link class="aly-btn-ghost" to="/student/study">
            <Route :size="14" /> 看课程学情
          </router-link>
        </div>
      </header>

      <section v-if="pageLoading" class="aly-panel loading-state" role="status">
        <span class="loading-spinner" />
        <p>{{ coursesLoading && !courses.length ? '正在读取课程目录…' : '正在读取学习路线…' }}</p>
      </section>

      <section v-else-if="!courses.length" class="aly-panel empty-state">
        <p>当前没有已就绪的课程目录。请先在知识库准备课程图谱与审核资源。</p>
        <router-link class="aly-btn-ghost" to="/student/library">去知识库</router-link>
      </section>

      <section v-else-if="!plan" class="route-empty aly-panel">
        <div class="empty-copy">
          <p class="empty-eyebrow mono">开始规划</p>
          <h2>生成一条可确认的学习路线</h2>
          <p>
            路线只负责“先学什么、每周怎么排”；阅读、练习、独立验证和掌握度仍由对话工作台与现有账本决定。
          </p>
        </div>
        <div class="empty-form">
          <label class="field">
            <span>这次想学什么（可选）</span>
            <input
              v-model="form.goal"
              maxlength="400"
              placeholder="例如：这周先把图学完；或只安排第 6 章"
            />
          </label>
          <div class="form-row">
            <label class="field">
              <span>每周可用时间</span>
              <select v-model.number="form.weeklyMinutes">
                <option :value="60">每周约 1 小时</option>
                <option :value="120">每周约 2 小时</option>
                <option :value="180">每周约 3 小时</option>
                <option :value="240">每周约 4 小时</option>
                <option :value="300">每周约 5 小时</option>
              </select>
            </label>
            <label class="field">
              <span>期限（可选）</span>
              <input v-model="form.deadline" type="date" />
            </label>
          </div>
          <div class="empty-actions">
            <button class="aly-btn" type="button" :disabled="generating || pageLoading" @click="generate">
              {{ generating ? '正在生成路线草案…' : '生成学习路线草案' }}
              <ArrowRight v-if="!generating" :size="15" />
            </button>
            <button class="aly-btn-ghost" type="button" @click="router.push('/student/study')">
              先看课程学情
            </button>
          </div>
          <p v-if="planError" class="inline-error" role="alert">{{ planError }}</p>
        </div>
      </section>

      <template v-else-if="plan">
        <section class="route-hero aly-panel">
          <div class="hero-main">
            <div class="hero-kicker">
              <span class="plan-status" :class="isDraft ? 'draft' : 'active'">
                {{ planStatusLabels[plan.status] }}
              </span>
              <span v-if="plan.plan_version" class="hero-version mono">版本 {{ plan.plan_version }}</span>
              <span class="hero-evidence">{{ evidenceText }}</span>
              <router-link class="hero-evidence-link" to="/student/study">看完整学情</router-link>
              <button class="hero-detail-link" type="button" @click="openDetail">路线说明</button>
            </div>
            <h2 class="hero-title">{{ plan.message || plan.summary || '按当前证据安排学习顺序。' }}</h2>
            <p class="hero-goal" v-if="plan.goal_text">目标：{{ plan.goal_text }}</p>
            <p class="hero-schedule">{{ scheduleLine }}</p>
          </div>
          <div class="hero-progress">
            <div class="progress-number mono">
              {{ plan.progress.completed }}<small>/{{ plan.progress.total }}</small>
            </div>
            <span class="progress-label">步已完成</span>
            <div class="progress-track"><span :style="{ width: progressPercent + '%' }" /></div>
          </div>
          <div v-if="plan.evidence_changed" class="evidence-changed">
            <span>学情已有更新；进展会按新证据重算。</span>
            <button type="button" @click="openAdjust">查看调整建议 <ArrowRight :size="13" /></button>
          </div>
        </section>

        <section v-if="isDraft" class="draft-banner aly-panel">
          <div class="draft-copy">
            <p class="draft-eyebrow mono">待确认草案</p>
            <h2>先确认这条路线，再开始下一步</h2>
            <p>
              确认后才会成为当前路线；确认前不会改任务、掌握度或已有路线。
              <template v-if="activePlan"> 当前生效的是版本 {{ activePlan.plan_version }}。</template>
            </p>
          </div>
          <div class="draft-actions">
            <button class="aly-btn" type="button" :disabled="confirming" @click="confirm">
              {{ confirming ? '正在确认…' : '确认这条路线' }} <CheckCircle2 v-if="!confirming" :size="15" />
            </button>
            <button class="aly-btn-ghost" type="button" :disabled="confirming" @click="archive">
              放弃草案
            </button>
          </div>
        </section>

        <section v-if="nextStep" class="next-card">
          <div class="next-copy">
            <p class="next-eyebrow mono">下一步</p>
            <h2>{{ planStepTitle(nextStep) }}</h2>
            <p class="next-reason">{{ stepReasonText(nextStep) }}</p>
            <div class="next-meta">
              <span>约 {{ nextStep.estimated_minutes }} 分钟</span>
              <span v-if="nextStep.method_label">{{ nextStep.method_label }}</span>
              <span v-if="nextStep.completed">已完成</span>
            </div>
          </div>
          <button
            class="aly-btn next-btn"
            type="button"
            :disabled="isDraft || !activePlan || nextStep.completed || !nextStep.available"
            @click="openStep(nextStep)"
          >
            {{ nextActionLabel }} <ArrowRight :size="15" />
          </button>
        </section>

        <section class="week-block aly-panel">
          <header class="week-head">
            <div>
              <p class="week-eyebrow mono">本周建议</p>
              <h2>按顺序推进，不一次铺满</h2>
            </div>
            <span class="week-total mono">约 {{ weeklyMinutes }} 分钟</span>
          </header>

          <ol v-if="weekly.length" class="week-list">
            <li v-for="step in weekly" :key="step.id" class="week-item" :class="stepClass(step)">
              <span class="week-index mono">{{ step.position }}</span>
              <div class="week-body">
                <h3>{{ planStepTitle(step) }}</h3>
                <p>{{ stepReasonText(step) }}</p>
                <div class="week-meta">
                  <span>约 {{ step.estimated_minutes }} 分钟</span>
                  <span v-if="step.method_label">{{ step.method_label }}</span>
                </div>
              </div>
              <button
                class="week-action"
                type="button"
                :disabled="isDraft || !activePlan || step.completed || !step.available"
                @click="openStep(step)"
              >
                {{ stepAction(step) }}
              </button>
            </li>
          </ol>
          <p v-else class="week-empty">本周还没有安排；可以查看后续步骤或调整路线。</p>

          <details v-if="later.length" class="later-block">
            <summary>后续 {{ later.length }} 步</summary>
            <ol class="later-list">
              <li v-for="step in later" :key="step.id" :class="stepClass(step)">
                <span class="later-index mono">{{ step.position }}</span>
                <div class="later-body">
                  <h3>{{ planStepTitle(step) }}</h3>
                  <p>{{ stepReasonText(step) }}</p>
                </div>
                <button
                  class="week-action"
                  type="button"
                  :disabled="isDraft || !activePlan || step.completed || !step.available"
                  @click="openStep(step)"
                >
                  {{ stepAction(step) }}
                </button>
              </li>
            </ol>
          </details>
        </section>

        <section class="route-actions">
          <template v-if="!isDraft">
            <button class="aly-btn-ghost" type="button" @click="openAdjust">
              <SlidersHorizontal :size="14" /> 调整路线
            </button>
            <button class="aly-btn-ghost danger" type="button" :disabled="ending" @click="endPlan">
              {{ ending ? '正在结束…' : '结束当前路线' }}
            </button>
          </template>
          <button class="aly-btn-ghost" type="button" @click="openHistory">
            <History :size="14" /> 版本历史
          </button>
          <span class="route-note">路线只导航，不绑定任务；阅读、练习和验证仍在对话工作台。</span>
        </section>

        <p v-if="planError" class="inline-error" role="alert">{{ planError }}</p>
      </template>

      <section v-else-if="planError" class="aly-panel error-state" role="alert">
        <p>{{ planError }}</p>
        <button class="aly-btn-ghost" type="button" @click="refresh">重新读取</button>
      </section>
    </div>

    <PlanAdjustDrawer
      :open="showAdjust"
      :plan="plan"
      :proposal="proposal"
      :loading="proposalLoading"
      :error="proposalError"
      :generating="generating"
      @close="showAdjust = false"
      @retry="loadProposal"
      @regenerate="regenerate"
    />
    <PlanDetailDrawer
      :open="showDetail"
      :plan="plan"
      @close="showDetail = false"
      @contract="openContract"
    />
    <RouteHistoryDrawer
      :open="showHistory"
      :items="history"
      @close="showHistory = false"
    />
  </div>
</template>

<style scoped lang="scss">
.route-page {
  padding-top: 24px;
}

.route-shell {
  gap: 16px;
}

.route-topbar {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding: 0 2px;
}

.topbar-eyebrow {
  margin: 0 0 3px;
  font-size: 10px;
  letter-spacing: .08em;
  color: var(--text-tertiary);
}

.topbar-title h1 {
  margin: 0;
  font-size: 23px;
  line-height: 1.2;
  font-weight: 800;
  color: var(--text-primary);
}

.topbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.course-select {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--text-tertiary);
}

.course-select select {
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  padding: 6px 10px;
  background: var(--bg-content);
  color: var(--text-primary);
  font: inherit;
  font-size: 11px;
}

.route-empty {
  display: grid;
  grid-template-columns: minmax(0, .95fr) minmax(0, 1.05fr);
  gap: 26px;
  padding: 30px;
  background:
    radial-gradient(120% 140% at 0% 0%, var(--accent-soft), transparent 46%),
    var(--bg-secondary);
}

.empty-copy h2 {
  margin: 0 0 8px;
  font-size: 24px;
  line-height: 1.35;
  font-weight: 800;
  color: var(--text-primary);
}

.empty-eyebrow {
  margin: 0 0 6px;
  font-size: 10px;
  letter-spacing: .08em;
  color: var(--color-primary);
}

.empty-copy p:not(.empty-eyebrow) {
  margin: 0;
  max-width: 480px;
  font-size: 13px;
  line-height: 1.8;
  color: var(--text-secondary);
}

.empty-form {
  display: flex;
  flex-direction: column;
  gap: 13px;
  padding: 18px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  background: var(--bg-container);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex: 1;
  min-width: 160px;
}

.field span {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-secondary);
}

.field input,
.field select {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  padding: 9px 10px;
  background: var(--bg-content);
  color: var(--text-primary);
  font: inherit;
  font-size: 12px;
}

.form-row {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}

.empty-actions {
  display: flex;
  align-items: center;
  gap: 9px;
  flex-wrap: wrap;
}

.inline-error {
  margin: 0;
  color: var(--red);
  font-size: 11px;
}

.route-hero {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 150px;
  gap: 18px;
  align-items: center;
  padding: 24px 26px;
  background:
    radial-gradient(110% 140% at 0% 0%, var(--accent-soft), transparent 50%),
    var(--bg-secondary);
}

.hero-main {
  min-width: 0;
}

.hero-kicker {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 10px;
  color: var(--text-tertiary);
}

.plan-status {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 700;
}

.plan-status.active {
  color: var(--green);
  background: rgba(69, 208, 158, .1);
}

.plan-status.draft {
  color: var(--color-primary);
  background: var(--accent-soft);
}

.hero-version {
  font-size: 9px;
  color: var(--text-tertiary);
}

.hero-evidence {
  margin-left: auto;
  font-size: 10px;
}

.hero-evidence-link {
  color: var(--color-primary);
  font-size: 10px;
  text-decoration: none;
}

.hero-evidence-link:hover {
  text-decoration: underline;
}

.hero-detail-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 10px;
}

.hero-detail-link:hover {
  color: var(--color-primary);
}

.hero-title {
  margin: 9px 0 0;
  font-size: 20px;
  line-height: 1.55;
  font-weight: 700;
  color: var(--text-primary);
}

.hero-goal {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.hero-schedule {
  margin: 7px 0 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

.hero-progress {
  display: flex;
  flex-direction: column;
  gap: 5px;
  justify-self: end;
  min-width: 130px;
}

.progress-number {
  font-size: 32px;
  line-height: 1;
  font-weight: 800;
  color: var(--color-primary);
}

.progress-number small {
  font-size: 14px;
  color: var(--text-tertiary);
}

.progress-label {
  font-size: 10px;
  color: var(--text-tertiary);
}

.progress-track {
  height: 5px;
  border-radius: 999px;
  background: var(--bg-divider);
  overflow: hidden;
}

.progress-track span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--color-primary), var(--green));
  transition: width .3s ease;
}

.evidence-changed {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 9px 11px;
  border-radius: var(--radius-sm);
  background: rgba(216, 102, 77, .08);
  color: var(--orange);
  font-size: 11px;
}

.evidence-changed button {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font-size: 11px;
  font-weight: 700;
}

.next-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
  padding: 22px 26px;
  border: 1px solid var(--accent-border);
  border-radius: var(--radius-lg);
  background:
    linear-gradient(135deg, var(--accent-soft), transparent 55%),
    var(--bg-secondary);
  box-shadow: 0 10px 30px rgba(0, 0, 0, .12);
}

.next-copy {
  flex: 1;
  min-width: 0;
}

.next-eyebrow {
  margin: 0 0 5px;
  font-size: 10px;
  letter-spacing: .08em;
  color: var(--color-primary);
}

.next-copy h2 {
  margin: 0;
  font-size: 19px;
  line-height: 1.45;
  font-weight: 800;
  color: var(--text-primary);
}

.next-reason {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-secondary);
}

.next-meta {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 6px;
  font-size: 10px;
  color: var(--text-tertiary);
}

.next-btn {
  flex-shrink: 0;
  padding: 10px 20px;
}

.week-block {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 22px 24px;
}

.week-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.week-eyebrow {
  margin: 0 0 4px;
  font-size: 10px;
  letter-spacing: .08em;
  color: var(--color-primary);
}

.week-head h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 800;
  color: var(--text-primary);
}

.week-total {
  padding: 4px 10px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  font-size: 10px;
  color: var(--text-tertiary);
  white-space: nowrap;
}

.week-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.week-item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 12px 12px 12px 13px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-container);
  transition: border-color .16s ease, background .16s ease;
}

.week-item:hover {
  border-color: var(--accent-border);
  background: var(--bg-secondary);
}

.week-item.step-next {
  border-color: var(--accent-border);
  background: var(--accent-soft);
}

.week-item.step-done {
  opacity: .62;
}

.week-item.step-unavailable {
  border-style: dashed;
  opacity: .68;
}

.week-index {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  flex: 0 0 26px;
  border-radius: 50%;
  background: var(--bg-content);
  color: var(--text-tertiary);
  font-size: 10px;
  font-weight: 700;
}

.step-next .week-index {
  background: var(--color-primary);
  color: #fff;
}

.week-body {
  flex: 1;
  min-width: 0;
}

.week-body h3 {
  margin: 0;
  font-size: 13px;
  line-height: 1.45;
  font-weight: 700;
  color: var(--text-primary);
}

.week-body p {
  margin: 3px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.week-meta {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 5px;
  font-size: 9px;
  color: var(--text-tertiary);
}

.week-action {
  flex-shrink: 0;
  padding: 5px 10px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-secondary);
  font-size: 10px;
  white-space: nowrap;
}

.week-action:hover:not(:disabled) {
  border-color: var(--accent-border);
  color: var(--color-primary);
}

.week-action:disabled {
  opacity: .55;
}

.week-empty {
  margin: 0;
  padding: 14px;
  border: 1px dashed var(--bg-divider);
  border-radius: var(--radius-sm);
  text-align: center;
  font-size: 11px;
  color: var(--text-tertiary);
}

.later-block {
  border-top: 1px dashed var(--bg-divider);
  padding-top: 10px;
}

.later-block summary {
  cursor: pointer;
  font-size: 11px;
  color: var(--text-tertiary);
}

.later-list {
  list-style: none;
  margin: 10px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.later-list li {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 9px 10px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-container);
}

.later-list li.step-done {
  opacity: .62;
}

.later-index {
  width: 22px;
  flex: 0 0 22px;
  text-align: center;
  font-size: 9px;
  color: var(--text-tertiary);
  padding-top: 2px;
}

.later-body {
  flex: 1;
  min-width: 0;
}

.later-body h3 {
  margin: 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-primary);
}

.later-body p {
  margin: 2px 0 0;
  font-size: 10px;
  line-height: 1.55;
  color: var(--text-tertiary);
}

.route-actions {
  display: flex;
  align-items: center;
  gap: 9px;
  flex-wrap: wrap;
  padding: 2px 2px 10px;
}

.route-actions .danger {
  color: var(--orange);
  border-color: rgba(216, 102, 77, .3);
}

.route-note {
  margin-left: auto;
  font-size: 10px;
  color: var(--text-tertiary);
}

.loading-state {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 28px 20px;
  color: var(--text-secondary);
  font-size: 12px;
}

.loading-spinner {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 2px solid var(--bg-divider);
  border-top-color: var(--color-primary);
  animation: route-spin .9s linear infinite;
}

@keyframes route-spin {
  to { transform: rotate(360deg); }
}

.draft-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  flex-wrap: wrap;
  padding: 20px 24px;
  border-color: var(--accent-border);
  background:
    linear-gradient(135deg, var(--accent-soft), transparent 60%),
    var(--bg-secondary);
}

.draft-eyebrow {
  margin: 0 0 5px;
  font-size: 10px;
  letter-spacing: .08em;
  color: var(--color-primary);
}

.draft-copy h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 800;
  color: var(--text-primary);
}

.draft-copy p:not(.draft-eyebrow) {
  margin: 5px 0 0;
  max-width: 620px;
  font-size: 11px;
  line-height: 1.7;
  color: var(--text-secondary);
}

.draft-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 40px 20px;
  color: var(--text-secondary);
  text-align: center;
}

.error-state {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  color: var(--red);
  font-size: 12px;
}

.error-state p {
  margin: 0;
}

@media (max-width: 820px) {
  .route-empty {
    grid-template-columns: 1fr;
    padding: 22px 18px;
  }

  .route-hero {
    grid-template-columns: 1fr;
    padding: 20px 18px;
  }

  .hero-progress {
    justify-self: start;
    width: 100%;
  }

  .hero-evidence {
    margin-left: 0;
  }

  .next-card {
    flex-direction: column;
    align-items: stretch;
    padding: 18px;
  }

  .next-btn {
    width: 100%;
    justify-content: center;
  }

  .week-block {
    padding: 18px 16px;
  }

  .week-item {
    flex-wrap: wrap;
  }

  .week-action {
    margin-left: 38px;
  }

  .route-note {
    margin-left: 0;
    width: 100%;
  }
}

@media (max-width: 720px) {
  .route-page {
    padding: 18px 14px 30px;
  }

  .route-topbar {
    align-items: flex-start;
  }

  .topbar-actions {
    width: 100%;
  }

  .course-select {
    flex: 1;
  }

  .course-select select {
    width: 100%;
  }

  .route-actions {
    align-items: stretch;
  }

  .route-actions .aly-btn,
  .route-actions .aly-btn-ghost {
    flex: 1;
    justify-content: center;
  }
}
</style>
