<script setup lang="ts">
import { STUDENT_EVIDENCE, STUDENT_LIBRARY, STUDENT_STUDY } from '@/router/paths'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowRight, CheckCircle2, History, RefreshCw, Route, SlidersHorizontal,
} from 'lucide-vue-next'
import PlanAdjustDrawer from '@/features/study-plan/PlanAdjustDrawer.vue'
import PlanDetailDrawer from '@/features/study-plan/PlanDetailDrawer.vue'
import RouteHistoryDrawer from '@/features/study-plan/RouteHistoryDrawer.vue'
import RouteVerificationDialog from '@/features/study-plan/RouteVerificationDialog.vue'
import {
  actionLabels, formatDate, formatCapturedAt, planStatusLabels, planStepTitle,
  quickVerificationAvailable, stepReasonText, weeklyMinutesLabel,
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
const showVerification = ref(false)
const verificationStep = ref<StudyPlanStep | null>(null)

const plan = computed(() => visiblePlan.value)
const pageLoading = computed(() =>
  (coursesLoading.value && !courses.value.length) || (planLoading.value && !plan.value))
const isDraft = computed(() => plan.value?.status === 'draft')
const nextStep = computed(() => plan.value?.next_step ?? null)
const weekly = computed(() => plan.value?.this_week ?? [])
const later = computed(() => plan.value?.later ?? [])
const courseName = computed(() => courses.value.find(course => course.course_id === courseId.value)?.course_name)
const courseQuery = computed(() => courseId.value ? { course_id: String(courseId.value) } : {})
const nextOutsideWeek = computed(() => nextStep.value && !weekly.value.some(step => step.id === nextStep.value?.id) ? nextStep.value : null)
const weeklyMinutes = computed(() =>
  weekly.value.reduce((sum, step) => sum + step.estimated_minutes, 0))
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
  if (!nextStep.value.available) return '暂不可用'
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
  if (!step.available) return '暂不可用'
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

function openVerification(step: StudyPlanStep) {
  if (!plan.value || isDraft.value || !activePlan.value || !quickVerificationAvailable(step)) return
  verificationStep.value = step
  showVerification.value = true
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
  void router.push({ path: STUDENT_EVIDENCE, query: { ...courseQuery.value, tab: 'contract' } })
}

function openHistory() {
  showHistory.value = true
  void loadHistory()
}

async function refresh() {
  if (!courseId.value) await loadCourses()
  if (courseId.value) await loadPlan()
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
  <div class="aly-page route-page">
    <div class="aly-container">
      <header class="course-heading route-topbar">
        <div><h1>学习路线</h1><p v-if="courseName">{{ courseName }}</p></div>
        <div class="topbar-actions">
          <label v-if="courses.length > 1" class="course-select">课程
            <select v-model="courseId" @change="onCourseChange">
              <option v-for="course in courses" :key="course.course_id" :value="course.course_id">{{ course.course_name }}</option>
            </select>
          </label>
          <button class="aly-btn-ghost" type="button" :disabled="coursesLoading || planLoading" @click="refresh">
            <RefreshCw :size="15" /> {{ coursesLoading || planLoading ? '刷新中…' : '刷新' }}
          </button>
          <RouterLink class="aly-btn-ghost" :to="{ path: STUDENT_STUDY, query: courseQuery }">
            <Route :size="15" /> 课程学情
          </RouterLink>
        </div>
      </header>

      <section v-if="pageLoading" class="aly-panel empty-state" role="status">
        {{ coursesLoading ? '正在读取课程目录…' : '正在读取学习路线…' }}
      </section>
      <section v-else-if="planError && !courses.length" class="aly-panel empty-state" role="alert">
        <p>{{ planError }}</p>
        <button class="aly-btn-ghost" type="button" @click="refresh">重新读取</button>
      </section>
      <section v-else-if="!courses.length" class="aly-panel empty-state">
        <p>暂无已就绪的课程。可先到学习资料准备课程图谱。</p>
        <RouterLink class="aly-btn-ghost" :to="STUDENT_LIBRARY">学习资料</RouterLink>
      </section>
      <section v-else-if="!plan" class="aly-panel route-empty">
        <div class="empty-copy">
          <h2>制定学习路线</h2>
          <p>选择每周可用时间。你也可以指定学习范围或期限，预览草案后再确认。</p>
        </div>
        <form class="empty-form" @submit.prevent="generate">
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
            <button class="aly-btn" type="submit" :disabled="generating || pageLoading">
              {{ generating ? '正在生成路线草案…' : '生成学习路线草案' }}
              <ArrowRight v-if="!generating" :size="15" />
            </button>
            <button class="aly-btn-ghost" type="button" @click="router.push({ path: STUDENT_STUDY, query: courseQuery })">
              先看课程学情
            </button>
          </div>
          <p v-if="planError" class="inline-error" role="alert">{{ planError }}</p>
        </form>
      </section>

      <template v-else>
        <section v-if="isDraft" class="aly-panel draft-banner">
          <div>
            <span class="pill draft">待确认草案</span>
            <h2>确认路线后开始学习</h2>
            <p v-if="activePlan">版本 {{ activePlan.plan_version }} 仍在使用。确认后会切换到这份路线。</p>
            <p v-else>确认后，这些步骤会加入你的学习路线。</p>
          </div>
          <div class="action-row">
            <button class="aly-btn" type="button" :disabled="confirming" @click="confirm">
              {{ confirming ? '正在确认…' : '确认这条路线' }} <CheckCircle2 v-if="!confirming" :size="16" />
            </button>
            <button class="aly-btn-ghost" type="button" :disabled="confirming" @click="archive">放弃草案</button>
          </div>
        </section>

        <div class="route-grid">
          <section class="route-steps">
            <div class="step-heading">
              <h2>本周安排</h2><span v-if="weeklyMinutes">约 {{ weeklyMinutes }} 分钟</span>
            </div>
            <div v-if="nextOutsideWeek" class="aly-panel next-card">
              <div><small>下一步</small><h3>{{ planStepTitle(nextOutsideWeek) }}</h3><p>{{ stepReasonText(nextOutsideWeek) }}</p></div>
              <div class="next-actions">
                <button v-if="!isDraft && activePlan && quickVerificationAvailable(nextOutsideWeek)"
                  class="aly-btn-ghost" type="button" @click="openVerification(nextOutsideWeek)">我会了，先考我</button>
                <button class="aly-btn" type="button" :disabled="isDraft || !activePlan || nextOutsideWeek.completed || !nextOutsideWeek.available"
                  @click="openStep(nextOutsideWeek)">{{ nextActionLabel }} <ArrowRight :size="16" /></button>
              </div>
            </div>
            <ol v-if="weekly.length" class="week-list stagger">
              <li v-for="(step, index) in weekly" :key="step.id" class="week-item" :class="stepClass(step)">
                <span class="week-index" aria-hidden="true"><CheckCircle2 v-if="step.completed" :size="17" /><template v-else>{{ step.position }}</template></span>
                <div class="week-content">
                  <div class="week-body">
                    <div v-if="step.id === nextStep?.id" class="current-label">下一步</div>
                    <h3>{{ planStepTitle(step) }}</h3>
                    <p v-if="!index || step.id === nextStep?.id || stepReasonText(step) !== stepReasonText(weekly[index - 1])">{{ stepReasonText(step) }}</p>
                    <small>{{ step.chapter_name }} · 约 {{ step.estimated_minutes }} 分钟</small>
                  </div>
                  <div class="week-actions">
                    <button v-if="!isDraft && activePlan && quickVerificationAvailable(step)"
                      class="aly-btn-ghost week-action" type="button" @click="openVerification(step)">我会了，先考我</button>
                    <button :class="step.id === nextStep?.id ? 'aly-btn next-btn' : 'aly-btn-ghost week-action'"
                      type="button" :disabled="isDraft || !activePlan || step.completed || !step.available" @click="openStep(step)">
                      {{ step.id === nextStep?.id ? nextActionLabel : stepAction(step) }}
                      <ArrowRight v-if="step.id === nextStep?.id" :size="16" />
                    </button>
                  </div>
                </div>
              </li>
            </ol>
            <p v-else class="aly-panel empty-state">本周暂无安排。</p>
            <details v-if="later.length" class="later-block">
              <summary>后续 {{ later.length }} 步</summary>
              <ol class="week-list">
                <li v-for="step in later" :key="step.id" class="week-item" :class="stepClass(step)">
                  <span class="week-index" aria-hidden="true">{{ step.position }}</span>
                  <div class="week-content">
                    <div class="week-body"><h3>{{ planStepTitle(step) }}</h3><p>{{ stepReasonText(step) }}</p></div>
                    <div class="week-actions">
                      <button v-if="!isDraft && activePlan && quickVerificationAvailable(step)"
                        class="aly-btn-ghost week-action" type="button" @click="openVerification(step)">我会了，先考我</button>
                      <button class="aly-btn-ghost week-action" type="button"
                        :disabled="isDraft || !activePlan || step.completed || !step.available" @click="openStep(step)">{{ stepAction(step) }}</button>
                    </div>
                  </div>
                </li>
              </ol>
            </details>
          </section>

          <aside class="route-aside" aria-label="路线概况">
            <section class="aly-panel route-overview">
              <h2>路线进度</h2>
              <div class="overview-meta">
                <span class="pill" :class="isDraft ? 'draft' : 'active'">{{ planStatusLabels[plan.status] }}</span>
                <span v-if="plan.plan_version">版本 {{ plan.plan_version }}</span>
                <span>{{ plan.progress.completed }} / {{ plan.progress.total }} 步</span>
              </div>
              <progress v-if="plan.progress.total" class="course-progress" :value="plan.progress.completed" :max="plan.progress.total" aria-label="路线完成步数" />
              <dl v-if="plan.goal_text"><dt>学习目标</dt><dd>{{ plan.goal_text }}</dd></dl>
              <p>{{ scheduleLine }}</p>
            </section>
            <section class="aly-panel route-overview">
              <h2>安排依据</h2>
              <p v-if="plan.message || plan.summary">{{ plan.message || plan.summary }}</p>
              <small>{{ evidenceText }}</small>
              <button class="evidence-button" type="button" @click="openDetail">路线说明 <ArrowRight :size="15" /></button>
              <p v-if="plan.evidence_changed" class="update-note">学情已有更新，进度已重新计算。</p>
              <button v-if="plan.evidence_changed && !isDraft" class="evidence-button" type="button" @click="openAdjust">查看调整建议</button>
            </section>
            <section class="route-actions">
              <template v-if="!isDraft">
                <button class="aly-btn-ghost" type="button" @click="openAdjust"><SlidersHorizontal :size="15" />调整路线</button>
                <button class="aly-btn-ghost" type="button" :disabled="ending" @click="endPlan">
                  {{ ending ? '正在结束…' : '结束当前路线' }}
                </button>
              </template>
              <button class="aly-btn-ghost" type="button" @click="openHistory"><History :size="15" />版本历史</button>
            </section>
          </aside>
        </div>
        <p v-if="planError" class="inline-error" role="alert">{{ planError }}</p>
      </template>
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
    <RouteVerificationDialog
      :open="showVerification"
      :plan-id="plan?.plan_id ?? null"
      :step="verificationStep"
      @close="showVerification = false"
    />
  </div>
</template>

<style scoped lang="scss">
.route-topbar,.topbar-actions,.action-row,.empty-actions,.form-row {
  display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
}
.route-topbar { justify-content: space-between; }
.route-topbar p { color: var(--text-tertiary); font-size: 14px; padding-top: 4px; }
.course-select { display: flex; align-items: center; gap: 7px; font-size: 13px; }
.course-select select,.field :is(input,select) {
  min-width: 0; border: 1px solid var(--border-strong); background: var(--bg-secondary); color: var(--text-primary);
  border-radius: var(--radius-sm); padding: 8px 10px; min-height: 40px; font-size: 14px;
}
.route-empty { display: grid; grid-template-columns: minmax(0,.85fr) minmax(0,1.15fr); gap: 23px; padding: clamp(16px, 3vw, 29px); }
.empty-copy h2,.draft-banner h2 { color: var(--text-primary); font-size: 22px; font-weight: 740; }
.empty-copy p,.draft-banner p { font-size: 14px; line-height: 1.65; margin-top: 6px; color: var(--text-secondary); }
.empty-form { display: grid; gap: 13px; min-width: 0; }
.field { display: flex; flex-direction: column; gap: 5px; font-size: 13px; flex: 1 1 145px; min-width: 0; }
.field :is(input,select) { width: 100%; }
.empty-state { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding: 21px; font-size: 14px; }
.draft-banner,.next-card { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; background: var(--accent-soft); padding: 15px 17px; }
.draft-banner .pill { margin-bottom: 6px; }
.pill { display: inline-block; padding: 2px 7px; border-radius: 5px; font-size: 12px; font-weight: 650; }
.pill.draft { color: var(--color-primary); border: 1px solid var(--accent-border); }
.pill.active { color: var(--green); background: var(--soft-right-bg); }
.route-grid { display: grid; grid-template-columns: minmax(0,1fr) minmax(233px,287px); align-items: start; gap: clamp(16px,2.2vw,29px); }
.route-steps,.route-aside { display: grid; gap: 14px; min-width: 0; }
.step-heading { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; border-bottom: 1px solid var(--bg-divider); padding-bottom: 9px; }
.step-heading h2,.route-overview h2 { color: var(--text-primary); font-size: 18px; font-weight: 750; }
.step-heading span,.overview-meta,.route-overview small { font-size: 13px; color: var(--text-tertiary); }
.week-list { list-style: none; display: grid; position: relative; }
.week-list::before { content: ''; position: absolute; inset: 21px auto 25px 14px; width: 1px; background: var(--border-strong); }
.week-item { display: grid; grid-template-columns: 29px minmax(0,1fr); gap: 11px; position: relative; }
.week-index { display: grid; place-items: center; height: 29px; margin-top: 10px; color: var(--text-secondary); background: var(--bg-primary); border: 1px solid var(--border-strong); border-radius: 50%; font-size: 13px; font-weight: 650; }
.week-content { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 9px 13px; margin: 0 0 4px; padding: 10px 12px; border-bottom: 1px solid var(--bg-divider); }
.week-body { flex: 1 1 170px; min-width: 0; }
.week-body h3,.next-card h3 { color: var(--text-primary); font-size: 16px; font-weight: 690; overflow-wrap: anywhere; }
.week-body p,.next-card p { font-size: 13px; margin: 4px 0; overflow-wrap: anywhere; }
.week-body small { font-size: 12px; color: var(--text-tertiary); }
.step-next .week-content { background: var(--accent-soft); border: 1px solid var(--accent-border); border-radius: var(--radius-md); }
.step-next .week-index { background: var(--color-primary); color: var(--color-on-primary); border-color: var(--color-primary); }
.step-done .week-index { background: var(--soft-right-bg); color: var(--green); }
.step-unavailable .week-content { border-style: dashed; }
.current-label,.next-card small { color: var(--color-primary); font-size: 12px; font-weight: 720; }
.week-action { min-height: 37px; padding-inline: 10px; }
.week-actions,.next-actions { display: flex; flex-wrap: wrap; gap: 7px; align-items: center; }
.next-actions { justify-content: flex-end; }
.later-block { padding-top: 3px; }
.later-block summary { cursor: pointer; color: var(--text-primary); font-size: 14px; font-weight: 670; padding: 7px 0; }
.later-block .week-list { margin-top: 7px; }
.route-overview { display: grid; gap: 9px; padding: 16px; font-size: 14px; overflow-wrap: anywhere; }
.route-overview h2 { border-bottom: 1px solid var(--bg-divider); padding-bottom: 8px; }
.overview-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.overview-meta span:last-child { margin-left: auto; }
.route-overview dt { color: var(--text-tertiary); font-size: 13px; }
.route-overview dd { font-weight: 630; color: var(--text-primary); }
.evidence-button { align-self: start; justify-self: start; display: inline-flex; gap: 5px; align-items: center; color: var(--color-primary); font-size: 13px; font-weight: 670; min-height: 34px; }
.evidence-button:hover { text-decoration: underline; }
.update-note { color: var(--orange); }
.route-actions { display: flex; flex-wrap: wrap; gap: 7px; }
.route-actions .aly-btn-ghost { background: var(--bg-secondary); }
.inline-error { font-size: 14px; color: var(--red); }
@media (max-width: 1060px) { .route-grid { grid-template-columns: minmax(0, 1fr) minmax(220px,245px); } }
@media (max-width: 760px) { .route-grid,.route-empty { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 540px) { .week-item { gap: 6px; } .week-content { padding-inline: 9px; } .next-btn { width: 100%; } }

.route-grid { gap: var(--section-gap); }
.week-list { row-gap: 16px; }
.week-item.step-done:not(:last-child)::after {
  content: ''; position: absolute; left: 14px; top: 39px;
  height: calc(100% - 13px); width: 2px; background: var(--green);
  transform-origin: top; animation: route-line 460ms var(--out) 100ms backwards;
}
.week-item.step-done h3 { color: var(--text-secondary); }
.week-content { transition: background-color 280ms, border-color 280ms; }
.week-list::before { transform-origin: top; animation: route-line 650ms var(--out); }
@keyframes route-line { from { scale: 1 0; } }
.week-index { transition: background-color 280ms, color 280ms; }
.step-next .week-index, .step-done .week-index svg { animation: confirm 380ms var(--out); }
.later-block[open] > ol { animation: rise var(--motion-base) var(--out); }

</style>
