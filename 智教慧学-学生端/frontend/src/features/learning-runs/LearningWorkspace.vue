<script setup lang="ts">
import { STUDENT_EVIDENCE, STUDENT_KNOWLEDGE, STUDENT_ROUTE, STUDENT_STUDY } from '@/router/paths'
import { allowsMotion } from '@/motion'
import { computed, nextTick, onBeforeUnmount, onMounted, provide, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowRight, BookOpen, ChevronRight, History, ListChecks } from 'lucide-vue-next'
import GoalConversation from './GoalConversation.vue'
import GoalCard from './GoalCard.vue'
import ConfirmedRoutePanel from './ConfirmedRoutePanel.vue'
import ActivityWorkspace from './ActivityWorkspace.vue'
import TaskInfoDetails from './TaskInfoDetails.vue'
import DiagnosisDrawer from './DiagnosisDrawer.vue'
import TaskHistoryDrawer from './TaskHistoryDrawer.vue'
import WorkspaceActivityHistory from './WorkspaceActivityHistory.vue'
import ActivityReviewDialog from './ActivityReviewDialog.vue'
import type { LearningRun } from '@/api/learningRuns'
import { learningWorkspaceKey } from './workspaceContext'
import { useLearningWorkspace } from './useLearningWorkspace'
import RuntimeChatPanel from '@/features/learning-entry/RuntimeChatPanel.vue'
import './learningWorkspace.css'

const workspace = useLearningWorkspace()
const route = useRoute()
const linkedPractice = computed(() => Boolean(route.query.skill_id || route.query.conversation_id))
provide(learningWorkspaceKey, workspace)
const {
  router, tasks, currentRun, goalSession, error, catalogError, listError, notice,
  busy, busyText, disabled, pending, loading, reading, requestedTask, resumableRun, mobileTab,
  diagnosisOpen, tutoringOpen, historyOpen, closeDrawers, closeHistory, openHistory, openDiagnosis, selectMobileTab,
  currentActivity, resolving, lastResult, resultActivity, closeTutoringDrawer, relatedSources, statusLabel,
  studyNavigation, studyNavigationLoading, studyNavigationError, chooseStudySection, courseId, courses,
  view, activityOptions, goal, endConfirm, end,
} = workspace

const goalEntry = ref<HTMLDetailsElement>()
const runtimeChatPanel = ref<InstanceType<typeof RuntimeChatPanel>>()
const chatTaskMode = ref(true)
const initialTaskRequested = Boolean(requestedTask.value)
const canStartChatGoal = computed(() => !currentRun.value && !goalSession.value && !goal.value.trim())

function syncChatTaskMode(enabled: boolean) {
  chatTaskMode.value = enabled
  if (!enabled && mobileTab.value === 'route') void selectMobileTab('study')
}

async function prepareBfsVerification() {
  if (!canStartChatGoal.value) return
  goal.value = '只练 BFS 手推，做两道未见的独立验证题'
  await nextTick()
  if (goalEntry.value) {
    goalEntry.value.open = true
    goalEntry.value.querySelector('textarea')?.focus()
  }
}

const runtimeTaskContext = computed(() => {
  const run = currentRun.value
  if (!run) return null
  const activity = currentActivity.value
  const content = view.value?.content
  const plan = run.confirmed_goal?.plan
  const methods = Array.from(new Set([
    plan?.method,
    ...(plan?.method_options ?? []).map(item => item.method),
  ].filter(Boolean).map(item => String(item))))
  return {
    runId: run.id,
    goal: run.goal,
    status: run.status,
    activityId: activity?.id ?? null,
    activityTitle: activity?.title ?? null,
    activityMode: activity?.mode ?? null,
    attemptId: activity?.attempt?.id ?? null,
    lastAttemptId: lastResult.value?.receipt.id ?? null,
    sectionUid: run.confirmed_goal?.plan.scope.section_uid ?? run.section_uid ?? null,
    runVersion: run.version,
    attemptVersion: null,
    questionDescription: content?.question_description ?? null,
    answerFormat: activity?.answer_format ?? null,
    answerFields: content?.answer_fields ?? [],
    answerOptions: activityOptions.value,
    fieldInput: content?.field_input ?? null,
    method: plan?.method || null,
    methods,
  }
})

function openRuntimeDiagnosis(attemptId: string) {
  openDiagnosis(attemptId)
}

function refreshRuntimeTask() {
  void tasks.readCurrent()
}

async function suspendRuntimeTask() {
  const run = currentRun.value
  if (!run || !['active', 'paused'].includes(run.status)) return true
  const activity = currentActivity.value
  if (run.status === 'paused' && !(activity?.mode === 'independent_check' && activity.attempt?.status === 'open')) return true
  const result = await tasks.control('suspend_for_chat')
  return result?.id === run.id && result.status === 'paused'
}

async function resumeRuntimeTask() {
  const result = await tasks.control('resume')
  if (result?.status === 'active') runtimeChatPanel.value?.enableTaskMode()
}

const studySectionLabels: Record<string, string> = {
  verified: '已独立验证', in_progress: '进行中', observed_difficulty: '观察到困难',
  pending_verification: '待独立验证', unevaluated: '尚未评估',
}

const contextualCourseId = computed(() => currentRun.value?.course_id ?? studyNavigation.value?.course_id ?? courseId.value)
const selectedScope = computed(() => currentRun.value?.confirmed_goal?.plan.scope ?? studyNavigation.value?.target)
const courseName = computed(() => studyNavigation.value?.course_name
  || courses.value.find(course => course.course_id === contextualCourseId.value)?.course_name)
const chapterName = computed(() => selectedScope.value?.chapter_name ?? studyNavigation.value?.chapter_name)
const sectionName = computed(() => selectedScope.value?.section_name ?? studyNavigation.value?.section?.section_name)
const goalTitle = computed(() => (chatTaskMode.value ? currentRun.value?.goal : '')
  || goalSession.value?.original_goal || sectionName.value || '学习工作台')
const courseQuery = computed(() => contextualCourseId.value ? { course_id: String(contextualCourseId.value) } : {})
const completedActivities = computed(() => currentRun.value?.activities.filter(activity => activity.status === 'completed').length ?? 0)
const resumedFromRoute = computed(() => !!currentRun.value
  && studyNavigation.value?.existing_run?.id === currentRun.value.id)
const drawerOpen = computed(() => diagnosisOpen.value || historyOpen.value)
const routePanel = ref<HTMLElement | null>(null)
const routeToggle = ref<HTMLButtonElement | null>(null)
const activityReview = ref<InstanceType<typeof ActivityReviewDialog>>()
async function showConversationRoute() {
  if (mobileTab.value === 'route') return selectMobileTab('study')
  await selectMobileTab('route')
  routePanel.value?.focus()
}
function showActivityReview(activityId?: string, focusId?: string) {
  activityReview.value?.open(activityId, focusId)
}

async function showConversationResult(attemptId: string) {
  await selectMobileTab('study')
  await tasks.readResult(attemptId)
}

async function reviewHistoryRun(run: LearningRun) {
  closeHistory()
  if (currentRun.value?.id !== run.id) await tasks.open(run)
  await nextTick()
  if (currentRun.value?.id === run.id) showActivityReview()
}
const root = ref<HTMLElement | null>(null)
const drawerHost = ref<HTMLElement | null>(null)
const focusable = 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'
let opener: HTMLElement | null = null
let inertBackground: HTMLElement | null = null
let previousInert = false

function releaseBackground() {
  if (inertBackground) inertBackground.inert = previousInert
  inertBackground = null
}

function drawerControls() {
  return [...(drawerHost.value?.querySelectorAll<HTMLElement>(focusable) ?? [])]
    .filter(element => element.getClientRects().length)
}

function onWorkspaceKeydown(event: KeyboardEvent) {
  if (!drawerOpen.value) {
    if (event.key !== 'Escape') return
    if (mobileTab.value === 'route') {
      event.preventDefault()
      void selectMobileTab('study').then(() => routeToggle.value?.focus())
    }
    return
  }
  if (event.key === 'Escape') {
    event.preventDefault()
    closeDrawers()
    return
  }
  if (event.key !== 'Tab') return
  const controls = drawerControls()
  if (!controls.length) return
  const first = controls[0]
  const last = controls[controls.length - 1]
  const active = document.activeElement
  if (!drawerHost.value?.contains(active) || (event.shiftKey ? active === first : active === last)) {
    event.preventDefault()
    ;(event.shiftKey ? last : first).focus()
  }
}

watch(drawerOpen, async open => {
  if (open) {
    opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    inertBackground = root.value?.closest<HTMLElement>('.shell') ?? root.value
    previousInert = inertBackground?.inert ?? false
    if (inertBackground) inertBackground.inert = true
    await nextTick()
    if (drawerOpen.value) drawerControls()[0]?.focus()
    return
  }
  releaseBackground()
  await nextTick()
  if (drawerOpen.value) return
  if (opener?.isConnected && opener.getClientRects().length) opener.focus({ preventScroll: true })
  else root.value?.querySelector<HTMLElement>('h1')?.focus({ preventScroll: true })
  opener = null
})

onMounted(() => window.addEventListener('keydown', onWorkspaceKeydown))
onBeforeUnmount(() => {
  releaseBackground()
  window.removeEventListener('keydown', onWorkspaceKeydown)
})

const focused = ref(false)
const lesson = ref<HTMLElement>()
// 只过渡内容，不重建作答组件或清空输入。
watch(() => currentActivity.value?.id, (id, last) => {
  if (!id || !last || !allowsMotion()) return
  const steps = currentRun.value?.activities ?? []
  const index = (key: typeof id) => steps.findIndex(step => step.id === key)
  const offset = index(id) < index(last) ? -16 : 16
  lesson.value?.animate?.([
    { opacity: .35, transform: `translateX(${offset}px)` },
    { opacity: 1, transform: 'none' },
  ], { duration: 240, easing: 'ease-out' })
}, { flush: 'post' })
</script>

<template>
  <div ref="root" class="learning-workspace conversation-workspace"
    :data-mobile-tab="mobileTab" :data-has-run="!!currentRun">
    <div class="ws-content">
      <header class="conversation-heading">
        <div class="conversation-heading-inner">
          <div class="conversation-title">
            <nav v-if="courseName || chapterName" class="lesson-breadcrumb" aria-label="课程位置">
              <RouterLink :to="{ path: STUDENT_ROUTE, query: courseQuery }">{{ courseName || '学习路线' }}</RouterLink>
              <template v-if="chapterName"><ChevronRight :size="13" /><span>{{ chapterName }}</span></template>
            </nav>
            <div class="lesson-title">
              <h1 tabindex="-1" :title="goalTitle">{{ goalTitle }}</h1>
              <span v-if="currentRun" class="ws-badge" :class="{ accent: currentRun.status === 'active' }">
                {{ statusLabel(currentRun) }}
              </span>
            </div>
          </div>
          <div class="workspace-header-actions">
            <button v-if="currentRun && chatTaskMode" class="ws-btn" type="button" :aria-pressed="focused" @click="focused = !focused">
              {{ focused ? '显示步骤与资料' : '专注学习' }}
            </button>
            <button v-if="resumableRun && !currentRun" class="ws-btn" @click="tasks.open(resumableRun)">
              继续上次学习<ArrowRight :size="14" />
            </button>
            <button v-if="currentRun?.status === 'active'" type="button" class="ws-btn" :disabled="disabled"
              @click="tasks.control('pause')">暂停任务</button>
            <button v-if="currentRun?.status === 'paused' || currentRun?.can_resume_verification" type="button"
              class="ws-btn" :disabled="disabled" @click="resumeRuntimeTask">
              {{ currentRun.can_resume_verification ? '继续独立验证' : '继续任务' }}
            </button>
            <button v-if="currentRun && !['completed', 'ended'].includes(currentRun.status)" type="button"
              class="ws-btn" :disabled="disabled || endConfirm" @click="endConfirm = true">结束任务</button>
            <router-link class="ws-btn ws-plan-link" :to="{ path: STUDENT_ROUTE, query: courseQuery }">
              学习路线
            </router-link>
            <button v-if="currentRun && chatTaskMode" ref="routeToggle" class="ws-btn conversation-route-toggle"
              aria-controls="conversation-route-panel" :aria-expanded="mobileTab === 'route'" @click="showConversationRoute">
              <ListChecks :size="15" />{{ mobileTab === 'route' ? '收起路线' : '任务路线' }}
            </button>
            <button class="ws-btn" @click="openHistory"><History :size="14" />任务历史</button>
          </div>
        </div>
        <div v-if="endConfirm && currentRun && !['completed', 'ended'].includes(currentRun.status)"
          class="ws-note workspace-end-confirm" role="group" aria-label="确认结束任务">
          <p>结束「{{ currentRun.goal }}」后，已保存的学习和作答会保留，未完成的活动仍显示未完成。</p>
          <div class="ws-actions">
            <button type="button" class="ws-btn primary" :disabled="disabled" @click="end">确认结束</button>
            <button type="button" class="ws-btn" @click="endConfirm = false">取消</button>
          </div>
        </div>
      </header>
      <div class="conversation-scroll">
      <div v-if="currentRun && chatTaskMode" class="conversation-utility">
        <TaskInfoDetails />
        <button type="button" class="ws-btn" @click="showActivityReview()"><History :size="14" />回看步骤</button>
      </div>
      <section v-if="!resumedFromRoute && (studyNavigationLoading || studyNavigationError || studyNavigation)"
        class="ws-card study-navigation-card" aria-label="已定位课程位置">
        <p v-if="studyNavigationLoading" class="ws-muted" role="status">正在读取学习路线导航…</p>
        <p v-else-if="studyNavigationError" class="ws-note ws-danger" role="alert">{{ studyNavigationError }}</p>
        <template v-else-if="studyNavigation">
          <p class="ws-eyebrow">已定位课程位置</p>
          <h2>{{ studyNavigation.chapter_name || '课程导航' }}<template v-if="studyNavigation.section"> · {{ studyNavigation.section.section_name }}</template><template v-if="studyNavigation.target?.method_label"> · {{ studyNavigation.target.method_label }}</template></h2>
          <p class="ws-muted">{{ studyNavigation.message }}</p>
          <div v-if="studyNavigation.status === 'needs_selection' && studyNavigation.chapter_sections.length"
            class="ws-target-list">
            <p class="ws-muted">选择小节</p>
            <button v-for="section in studyNavigation.chapter_sections" :key="section.section_uid"
              type="button" @click="chooseStudySection(section)">
              {{ section.section_name }} · {{ studySectionLabels[section.status] ?? section.status }}
            </button>
          </div>
          <p v-else-if="studyNavigation.existing_run" class="ws-note">
            已打开匹配任务，继续原进度；也可以查看课程学情了解其他小节。
          </p>
          <p v-else-if="studyNavigation.target" class="ws-note">
            已把「{{ studyNavigation.target.goal_text }}」填入下方目标；请核对并确认，只打开链接不会创建任务。
          </p>
          <div class="ws-actions">
            <button type="button" @click="router.push({ path: STUDENT_STUDY, query: courseQuery })">查看课程学情</button>
          </div>
        </template>
      </section>
      <details v-if="!currentRun && !goalSession?.plan" ref="goalEntry" class="goal-entry"
        :open="!!goalSession || !!studyNavigation?.target">
        <summary>开始新的学习目标</summary>
        <GoalConversation />
      </details>
      <p v-if="error" class="ws-note ws-danger" role="alert">{{ error }}</p>
      <div v-if="catalogError || listError" class="ws-note" role="alert">
        <p v-if="catalogError">{{ catalogError }}</p><p v-if="listError">{{ listError }}</p>
        <button :disabled="busy || loading || reading" @click="tasks.load">重新读取目录和列表</button>
      </div>
      <p v-if="notice" class="ws-note" role="status">{{ notice }}</p>
      <p v-if="busy" class="ws-note" role="status">{{ busyText }}</p>
      <div v-if="pending && !busy" class="ws-note pending" role="alert">
        <span>上一次操作尚未确认，重试会沿用同一个请求。</span>
        <button @click="tasks.retry">重试未确认操作</button>
      </div>
      <p v-if="(loading || reading) && !currentRun" class="ws-muted" role="status">正在读取学习任务…</p>

      <section v-if="requestedTask && !currentRun && !loading && !reading" class="ws-card">
        <h2>暂时无法打开这个任务</h2><p>请重试读取，或返回学习目标。</p>
        <div class="ws-actions">
          <button :disabled="busy" @click="tasks.load">重新读取任务</button>
          <button @click="router.push(tasks.taskLocation())">返回学习目标</button>
        </div>
      </section>

      <RuntimeChatPanel
        ref="runtimeChatPanel"
        v-if="mobileTab !== 'route'"
        :course-id="linkedPractice ? courseId : currentRun?.course_id ?? courseId"
        :task-context="runtimeTaskContext"
        :suspend-task="suspendRuntimeTask"
        :can-start-goal="canStartChatGoal"
        :initial-task-requested="initialTaskRequested"
        @open-history="openHistory"
        @open-diagnosis="openRuntimeDiagnosis"
        @task-changed="refreshRuntimeTask"
        @verify-bfs="prepareBfsVerification"
        @task-mode-change="syncChatTaskMode"
      >
        <div v-if="currentRun || !requestedTask" class="conversation-grid" :class="{ 'with-lesson': currentRun && chatTaskMode && !focused }">
          <section class="conversation-thread" aria-label="学习对话">
            <div v-if="currentRun && chatTaskMode" ref="lesson" class="conversation-activity">
              <ActivityWorkspace @ask-reading="(activityId, focusId, label) => runtimeChatPanel?.quoteReading(activityId, focusId, label)"
                @find-references="(topic, section) => runtimeChatPanel?.findReadingReferences(topic, section)"
            @review-reading="showActivityReview" />
            </div>
            <GoalCard v-if="!currentRun && goalSession?.plan" mode="confirm" conversation />
          </section>
          <aside v-if="currentRun && chatTaskMode && !focused" class="lesson-context" aria-label="本节上下文">
            <section class="ws-card">
              <h2>本节步骤</h2>
              <p v-if="currentRun.activities.length" class="ws-muted">已完成 {{ completedActivities }} / {{ currentRun.activities.length }} 步</p>
              <ol v-if="currentRun.activities.length" class="confirmed-route-steps">
                <li v-for="activity in currentRun.activities" :key="activity.id"
                  :class="{ current: activity.id === currentActivity?.id, 'state-done': activity.status === 'completed' }">
                  <div><strong>{{ activity.title }}</strong><small>{{ activity.id === currentActivity?.id ? '当前步骤' : activity.status === 'completed' ? '已完成' : '后续' }}</small></div>
                </li>
              </ol>
              <p v-else class="ws-muted">完成学习目标确认后，步骤会显示在这里。</p>
            </section>
            <section class="ws-card">
              <h2>本节资料</h2>
              <RouterLink class="material-link" :to="{ path: STUDENT_KNOWLEDGE, query: { module: contextualCourseId } }">
                <BookOpen :size="16" /> 教材目录 <ChevronRight :size="15" />
              </RouterLink>
              <RouterLink class="material-link" :to="{ path: STUDENT_EVIDENCE, query: courseQuery }">学习档案 <ChevronRight :size="15" /></RouterLink>
            </section>
          </aside>
        </div>
      </RuntimeChatPanel>

      <div v-if="currentRun && chatTaskMode && mobileTab === 'route'" class="conversation-grid">
        <aside id="conversation-route-panel" ref="routePanel" class="conversation-sidebar"
          tabindex="-1" aria-label="目标与路线">
          <GoalCard mode="summary" />
          <ConfirmedRoutePanel />
          <WorkspaceActivityHistory compact @review="showActivityReview" @result="showConversationResult" />
        </aside>
      </div>
      </div>


    </div>

    <ActivityReviewDialog v-if="currentRun" :key="currentRun.id" ref="activityReview" :run="currentRun" />
    <Teleport to="body">
      <div v-if="drawerOpen" ref="drawerHost" class="learning-workspace-layer">
        <div class="ws-backdrop" @click="closeDrawers" />
        <DiagnosisDrawer v-if="diagnosisOpen" />
        <TaskHistoryDrawer v-else-if="historyOpen" @review="reviewHistoryRun" />
      </div>
    </Teleport>
  </div>
</template>
