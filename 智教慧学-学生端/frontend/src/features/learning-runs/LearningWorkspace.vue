<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, provide, ref, watch } from 'vue'
import { ArrowDown, ArrowRight, ArrowUp, BookOpen, GitBranch, History, ListChecks, Sparkles } from 'lucide-vue-next'
import GoalConversation from './GoalConversation.vue'
import GoalCard from './GoalCard.vue'
import CircularQueueExample from './CircularQueueExample.vue'
import ConfirmedRoutePanel from './ConfirmedRoutePanel.vue'
import ActivityWorkspace from './ActivityWorkspace.vue'
import DiagnosisDrawer from './DiagnosisDrawer.vue'
import TaskHistoryDrawer from './TaskHistoryDrawer.vue'
import WorkspaceActivityHistory from './WorkspaceActivityHistory.vue'
import LearningTutoringHistory from './LearningTutoringHistory.vue'
import LearningMarkdown from './LearningMarkdown.vue'
import ConversationProcess from './ConversationProcess.vue'
import WorkspaceAssistantCard from './WorkspaceAssistantCard.vue'
import TutoringBfsExample from './TutoringBfsExample.vue'
import ConversationBfsDrawing from './ConversationBfsDrawing.vue'
import ConversationHuffmanExample from './ConversationHuffmanExample.vue'
import WorkspaceSelfCheck from './WorkspaceSelfCheck.vue'
import WorkspaceAssistantTurn from './WorkspaceAssistantTurn.vue'
import ShortestPathDrawing from './ShortestPathDrawing.vue'
import { workspaceToolSuggestions } from './workspaceToolSuggestions'
import { learningWorkspaceKey } from './workspaceContext'
import { useLearningWorkspace } from './useLearningWorkspace'
import { useWorkspaceConversation } from './useWorkspaceConversation'
import RuntimeChatPanel from '@/features/learning-entry/RuntimeChatPanel.vue'
import { runtimeEntryForAssignedVersion } from '@/features/learning-entry/entry'
import { teachingRuntimeApi } from '@/api/teachingRuntime'
import { listWorkspaceSections, type WorkspaceSection } from '@/api/learningDiscussion'
import './learningWorkspace.css'

const props = withDefaults(defineProps<{
  runtimePreview?: boolean
  autoEntry?: boolean
}>(), { runtimePreview: false, autoEntry: false })

const workspace = useLearningWorkspace()
provide(learningWorkspaceKey, workspace)
const {
  router, tasks, currentRun, goalSession, error, catalogError, listError, notice,
  busy, busyText, pending, loading, reading, requestedTask, resumableRun, mobileTab,
  diagnosisOpen, tutoringOpen, historyOpen, closeDrawers, openHistory, openDiagnosis, selectMobileTab,
  currentActivity, resolving, lastResult, resultActivity, closeTutoringDrawer, relatedSources, statusLabel,
  studyNavigation, studyNavigationLoading, studyNavigationError, chooseStudySection, courseId,
  view, activityOptions,
} = workspace

// 灰度入口：显式 runtime/legacy 优先；auto 由后端 /rollout 的稳定分桶决定。
const autoRuntime = ref(false)
const runtimeActive = computed(() => props.runtimePreview || autoRuntime.value)
watch([courseId, () => props.autoEntry], async ([id, auto]) => {
  if (!auto || !id) {
    autoRuntime.value = false
    return
  }
  try {
    const rollout = await teachingRuntimeApi.rollout(id)
    autoRuntime.value = runtimeEntryForAssignedVersion(rollout.assigned_version)
  } catch {
    // 读取失败时安全回退旧工作台；不把失败当成新版已放量。
    autoRuntime.value = false
  }
}, { immediate: true })

const runtimeTaskContext = computed(() => {
  const run = currentRun.value
  if (!run) return null
  const activity = currentActivity.value
  const content = view.value?.content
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
  }
})

function openRuntimeDiagnosis(attemptId: string) {
  openDiagnosis(attemptId)
}

function refreshRuntimeTask() {
  void tasks.readCurrent()
}

const studySectionLabels: Record<string, string> = {
  verified: '已独立验证', in_progress: '进行中', observed_difficulty: '观察到困难',
  pending_verification: '待独立验证', unevaluated: '尚未评估',
}

const goalTitle = computed(() => currentRun.value?.goal || goalSession.value?.original_goal || '学习对话')
const starters = [
  { goal: '先讲讲入队标记，再给我一道题', title: '讲解后做一道题', desc: '用 BFS 看什么时候标记入队' },
  { goal: '带我复习树的遍历', title: '树的遍历', desc: '先序、中序、后序分别怎么走' },
  { goal: '表长 7，线性探测，依次插入 26、12、62。为什么 62 落在 0？', title: '问一道具体题', desc: '按给出的关键字解释哈希表回绕' },
]
const resumeAction = computed(() => {
  const run = resumableRun.value
  if (run?.status === 'paused') return '恢复学习'
  if (run?.status === 'awaiting_confirmation') return '确认学习安排'
  return run?.next_activity_mode === 'learn' ? '继续阅读'
    : run?.next_activity_mode === 'practice' ? '继续练习'
    : run?.next_activity_mode === 'independent_check' ? '继续独立验证' : '继续当前活动'
})
const conversationGoalCard = ref<InstanceType<typeof GoalCard> | null>(null)
const {
  compose, blocked: composerBlocked, error: composerError, input: conversationInput, messages: conversationMessages,
  questionCard, timeline, sessionTurns, placeholder, validation, helpRequest, selectedReply, sendState, activityExample,
  fill, send, confirmHelp, cancelHelp, canReply, selectReply, focusTutor, retryReply,
  coachingReceipt, latestCoaching, activeCoachingPreview, historyFailed, loadHistory, confirmCoachingPractice,
  activeDiscussionPreview, latestDiscussionId, workspaceFocus, continueWorkspaceFocus, openDiscussionGoal,
  assistantMode, assistantSectionUid, updateAssistant, navigateAssistant, followupAssistant,
} = useWorkspaceConversation(workspace, () => conversationGoalCard.value?.confirm())
const toolSuggestions = computed(() => workspaceToolSuggestions(
  compose.value.trim() || timeline.value[timeline.value.length - 1]?.local?.text || currentRun.value?.goal || goalSession.value?.original_goal || '',
))
const directoryOpen = ref(false)
const directory = ref<WorkspaceSection[]>([])
const directoryLoading = ref(false)
const directoryError = ref(false)
const directoryLesson = ref('')
const directoryGroups = computed(() => {
  const chapters = new Map<string, WorkspaceSection[]>()
  for (const section of directory.value) {
    const key = section.name.split('.')[0]
    if (!chapters.has(key)) chapters.set(key, [])
    chapters.get(key)?.push(section)
  }
  return chapters
})
async function loadDirectory() {
  const course = courseId.value
  if (!course || directoryLoading.value || directory.value.length) return
  directoryLoading.value = true
  directoryError.value = false
  try {
    const result = await listWorkspaceSections(course)
    if (course === courseId.value) directory.value = result.sections
  } catch {
    if (course === courseId.value) directoryError.value = true
  } finally {
    directoryLoading.value = false
    if (course !== courseId.value && directoryOpen.value) void loadDirectory()
  }
}
watch(courseId, () => {
  directory.value = []
  directoryLesson.value = ''
  if (directoryOpen.value || assistantMode.value) void loadDirectory()
})
watch(assistantMode, async enabled => {
  if (enabled) { await loadDirectory(); conversationInput.value?.focus() }
}, { immediate: true })
function chooseDiscussionSection() {
  if (!directoryLesson.value) return
  fill(`讲讲 ${directoryLesson.value}，再给我一道题`)
  directoryOpen.value = false
}
function submitMessage(event?: KeyboardEvent) {
  if (event?.isComposing || event?.shiftKey || event?.keyCode === 229) return
  event?.preventDefault()
  if (!helpRequest.value) void send()
}
function sendSuggestion(text: string) {
  if (helpRequest.value) return
  void send(text)
}
function showCurrentActivity() {
  questionCard.value?.scrollIntoView({ block: 'start' })
}
const drawerOpen = computed(() => diagnosisOpen.value || historyOpen.value)
const showLegacyFeed = ref(false)
const routePanel = ref<HTMLElement | null>(null)
const routeToggle = ref<HTMLButtonElement | null>(null)
const goalOriginal = computed(() => {
  if (!currentRun.value) return goalSession.value?.original_goal
  const binding = currentRun.value.confirmed_goal
  if (binding?.session_id && goalSession.value?.id === binding.session_id) return goalSession.value.original_goal
  return binding?.plan?.quotes?.[0] || currentRun.value.goal
})
const statusSteps = computed(() => {
  if (!currentRun.value) return []
  return currentRun.value.activities.filter(item =>
    item.id === currentActivity.value?.id || item.status === 'completed')
})
const conversationStatus = computed(() => {
  if (resolving.value) return '正在理解目标'
  if (busy.value) return busyText.value
  if (currentRun.value?.status === 'completed') return '查看学习结果'
  if (currentRun.value?.status === 'paused') return '任务已暂停'
  if (lastResult.value?.receipt.correct === false && resultActivity.value?.diagnostic_check === 'bfs') return '核对这次作答'
  if (currentActivity.value?.mode === 'learn') return '阅读教材'
  if (currentActivity.value?.mode === 'practice') return '完成练习'
  if (currentActivity.value?.mode === 'independent_check') return '进行独立验证'
  return goalSession.value?.plan ? '核对学习目标' : '确定学习目标'
})
async function showConversationRoute() {
  if (mobileTab.value === 'route') return selectMobileTab('study')
  await selectMobileTab('route')
  routePanel.value?.focus()
}
async function showConversationResult(attemptId: string) {
  await selectMobileTab('study')
  await tasks.readResult(attemptId)
}
const root = ref<HTMLElement | null>(null)
const drawerHost = ref<HTMLElement | null>(null)
watch(() => [tutoringOpen.value, workspace.tutoringActivityId.value], async ([open]) => {
  if (!open) return
  await selectMobileTab('study')
  await nextTick()
  focusTutor()
  closeTutoringDrawer()
})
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
    if (helpRequest.value) {
      event.preventDefault()
      cancelHelp()
    } else if (mobileTab.value === 'route') {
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
</script>

<template>
  <div ref="root" class="learning-workspace conversation-workspace"
    :data-mobile-tab="mobileTab" :data-has-run="!!currentRun">
    <div class="ws-content">
      <header class="conversation-heading">
        <div class="conversation-heading-inner">
          <div class="conversation-title">
            <h1 tabindex="-1" :title="goalTitle">{{ goalTitle }}</h1>
            <span v-if="props.runtimePreview" class="ws-badge accent">新版工作台</span>
            <span v-else-if="props.autoEntry" class="ws-badge" :class="{ accent: runtimeActive }">
              {{ runtimeActive ? '新版' : '旧版' }}
            </span>
            <span v-if="currentRun" class="ws-badge" :class="{ accent: currentRun.status === 'active' }">
              {{ statusLabel(currentRun) }}
            </span>
          </div>
          <div class="workspace-header-actions">
            <router-link class="ws-btn ws-plan-link" to="/student/route">
              学习路线
            </router-link>
            <button v-if="currentRun" ref="routeToggle" class="ws-btn conversation-route-toggle"
              aria-controls="conversation-route-panel" :aria-expanded="mobileTab === 'route'" @click="showConversationRoute">
              <ListChecks :size="15" />{{ mobileTab === 'route' ? '收起路线' : '路线' }}
            </button>
            <button v-if="runtimeActive" class="ws-btn" @click="showLegacyFeed = !showLegacyFeed">
              {{ showLegacyFeed ? '收起旧记录' : '旧对话/记录' }}
            </button>
            <button class="ws-btn" @click="openHistory"><History :size="14" />历史</button>
          </div>
        </div>
      </header>
      <div class="conversation-scroll">
      <RuntimeChatPanel
        v-if="runtimeActive"
        :course-id="courseId"
        :task-context="runtimeTaskContext"
        @open-history="openHistory"
        @open-diagnosis="openRuntimeDiagnosis"
        @task-changed="refreshRuntimeTask"
      />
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

      <section v-if="studyNavigationLoading || studyNavigationError || studyNavigation"
        class="ws-card study-navigation-card" aria-label="来自学习路线">
        <p v-if="studyNavigationLoading" class="ws-muted" role="status">正在读取学习路线导航…</p>
        <p v-else-if="studyNavigationError" class="ws-note ws-danger" role="alert">{{ studyNavigationError }}</p>
        <template v-else-if="studyNavigation">
          <p class="ws-eyebrow">来自学习路线</p>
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
            已打开匹配任务，继续原进度；也可以返回课程学情查看其他小节。
          </p>
          <p v-else-if="studyNavigation.target" class="ws-note">
            已把「{{ studyNavigation.target.goal_text }}」填入下方目标；请核对并确认，只打开链接不会创建任务。
          </p>
          <div class="ws-actions">
            <button type="button" @click="router.push('/student/study')">返回课程学情</button>
          </div>
        </template>
      </section>

      <section v-if="requestedTask && !currentRun && !loading && !reading" class="ws-card">
        <h2>暂时无法打开这个任务</h2><p>请重试读取，或返回学习目标。</p>
        <div class="ws-actions">
          <button :disabled="busy" @click="tasks.load">重新读取任务</button>
          <button @click="router.push(tasks.taskLocation())">返回学习目标</button>
        </div>
      </section>

      <div v-else-if="currentRun || !requestedTask" class="conversation-grid">
        <section class="conversation-thread" aria-label="学习对话">
          <div v-if="!runtimeActive && !currentRun && !goalOriginal && !resolving && !timeline.length" class="conversation-welcome">
            <span class="conversation-avatar"><Sparkles :size="21" /></span>
            <div>
              <h2>今天想学什么？</h2>
              <p>可以问一个知识点、做一道自测，也可以说出你的学习目标。</p>
            </div>
          </div>
          <div v-if="!runtimeActive && !currentRun && !goalOriginal && !resolving && !timeline.length" class="conversation-starters" aria-label="示例目标">
            <button v-for="item in starters" :key="item.goal" type="button" :disabled="composerBlocked"
              @click="fill(item.goal)">
              <strong>{{ item.title }}</strong>
              <span>{{ item.desc }}</span>
            </button>
          </div>
          <div v-if="!currentRun && courseId && !goalOriginal" class="ws-card workspace-directory">
            <button class="ws-btn" type="button" :aria-expanded="directoryOpen" :disabled="composerBlocked"
              @click="directoryOpen = !directoryOpen; if (directoryOpen) void loadDirectory()">
              <BookOpen :size="16" />按课程目录选小节
            </button>
            <div v-if="directoryOpen" class="ws-actions">
              <p v-if="directoryLoading" role="status">正在读取课程目录…</p>
              <template v-else-if="directoryError">
                <p role="status">课程目录暂不可用。</p>
                <button class="ws-btn" type="button" @click="loadDirectory">重试</button>
              </template>
              <p v-else-if="!directory.length" role="status">当前课程没有可选小节。</p>
              <template v-else>
                <select v-model="directoryLesson" aria-label="选择课程小节" class="ws-btn">
                  <option value="" disabled>选择小节</option>
                  <optgroup v-for="[chapter, sections] in directoryGroups" :key="chapter" :label="`第 ${chapter} 章`">
                    <option v-for="section in sections" :key="section.uid" :value="section.name">{{ section.name }}</option>
                  </optgroup>
                </select>
                <button type="button" class="ws-btn" :disabled="!directoryLesson || composerBlocked"
                  @click="chooseDiscussionSection">填入讲解和自测</button>
              </template>
            </div>
          </div>
          <div v-if="!currentRun && workspaceFocus && (workspaceFocus.run_id || (workspaceFocus.goal_session_id && !goalSession))" class="ws-card resume-task">
            <div><h2>上次对话中的学习安排</h2></div>
            <button type="button" class="ws-btn" :disabled="composerBlocked" @click="continueWorkspaceFocus">
              {{ workspaceFocus.attempt_id ? '回到上次错题' : '继续上次安排' }}
            </button>
          </div>
          <div v-else-if="!currentRun && resumableRun && !goalSession" class="ws-card resume-task">
            <div>
              <p class="ws-eyebrow">上次的学习</p>
              <h2>{{ resumableRun.goal }}</h2>
            </div>
            <button class="ws-btn" @click="tasks.open(resumableRun)">{{ resumeAction }}<ArrowRight :size="14" /></button>
          </div>
          <div v-if="goalOriginal" class="conversation-user">
            <span>你</span>
            <p>{{ goalOriginal }}</p>
          </div>
          <template v-for="turn in sessionTurns" :key="turn.id">
            <div v-if="turn.answer" class="conversation-user"><span>你</span><p>{{ turn.answer }}</p></div>
            <div v-if="turn.question && turn.question !== goalSession?.question" class="conversation-reply"><p>{{ turn.question }}</p></div>
          </template>
          <div v-if="currentRun" ref="questionCard" class="conversation-activity">
            <ActivityWorkspace conversation @ask-checkpoint="send('这题哪一步错了？先给我一个提示。')" />
            <div v-if="coachingReceipt" class="ws-actions">
              <button type="button" class="ws-btn" :disabled="composerBlocked"
                @click="send('这题为什么错？先给我提示。')">分析这次作答</button>
            </div>
          </div>
          <div v-if="currentRun || goalSession?.plan || resolving" class="conversation-agent">
            <span class="conversation-avatar"><Sparkles :size="15" /></span>
            <div class="conversation-agent-label">
              <strong>学习助手</strong>
              <span :role="busy || resolving ? 'status' : undefined">{{ conversationStatus }}</span>
            </div>
          </div>
          <details v-if="statusSteps.length" class="conversation-trace">
            <summary>查看学习过程</summary>
            <ul>
              <li v-for="item in statusSteps" :key="item.id">
                <span>{{ item.status === 'completed' ? '已完成' : '当前' }}</span>
                {{ item.title }}
              </li>
            </ul>
          </details>
          <div v-if="!runtimeActive || showLegacyFeed" ref="conversationMessages" class="conversation-feed">
            <p v-if="historyFailed" class="ws-note" role="alert">
              未能读取上次对话。<button type="button" class="ws-btn" @click="loadHistory">重试</button>
            </p>
          <div v-if="timeline.length" class="conversation-messages" role="log" aria-label="学习对话记录">
            <template v-for="(turn, index) in timeline" :key="turn.id">
              <LearningTutoringHistory v-if="turn.record" :records="[turn.record]"
                :replyable="canReply(turn.record) ? [turn.record] : []"
                :disabled="composerBlocked" show-examples :expand-examples="index === timeline.length - 1" conversation
                @followup="selectReply" @retry="retryReply" />
              <article v-else-if="turn.local" class="conversation-turn">
                <div class="conversation-user"><span>你</span><p>{{ turn.local.text }}</p></div>
                <div class="conversation-reply" :class="{ 'conversation-resource-reply': turn.local.example || turn.local.reference }">
                  <div class="conversation-reply-label"><Sparkles :size="14" />学习助手</div>
                  <WorkspaceAssistantCard v-if="turn.local.assistantId" :turn-id="turn.local.assistantId"
                    :refresh-version="turn.local.assistantRevision" :scope="turn.local.assistantScope" />
                  <WorkspaceAssistantTurn v-else-if="turn.local.assistant" :turn="turn.local.assistant"
                    :disabled="composerBlocked || !!validation" @updated="updateAssistant"
                    @navigate="navigateAssistant" @followup="followupAssistant" />
                  <LearningMarkdown v-if="turn.local.reply && !turn.local.assistantId && !turn.local.assistant"
                    :content="turn.local.reply" />
                  <ShortestPathDrawing v-if="turn.local.problem?.graph && turn.local.problem.trace"
                    :graph="turn.local.problem.graph" :trace="turn.local.problem.trace" />
                  <template v-if="turn.local.coaching">
                    <details class="conversation-result-details">
                      <summary>依据 · 本次作答回执</summary>
                      <p>{{ turn.local.coaching.evidence.question }}</p>
                      <p>你提交的是 {{ turn.local.coaching.evidence.selected.join(' → ') }}。</p>
                    </details>
                    <WorkspaceSelfCheck v-if="turn.local.coaching.preview" :preview="turn.local.coaching.preview"
                      :disabled="composerBlocked || activeCoachingPreview !== turn.local.id"
                      @select="send('变式选 ' + $event, false, undefined, turn.local.coaching.id.slice(-36))" />
                    <div v-if="latestCoaching?.id === turn.local.id" class="ws-actions">
                      <button v-if="turn.local.coaching.focus === 'receipt' && turn.local.coaching.repair && turn.local.coaching.repair.correct !== true"
                        type="button" class="ws-btn" :disabled="composerBlocked" @click="fill('修正填 ')">重算这个检查值</button>
                      <button v-if="turn.local.coaching.focus === 'receipt'" type="button" class="ws-btn"
                        :disabled="composerBlocked" @click="send('给我一道变式。')">做一道变式</button>
                      <button v-if="turn.local.coaching.proposal && lastResult?.canRetryPractice"
                        type="button" class="ws-btn" :disabled="composerBlocked || !!pending"
                        @click="confirmCoachingPractice(turn.local.coaching)">确认开始正式补练</button>
                    </div>
                  </template>
                  <template v-if="turn.local.discussion">
                    <p class="ws-muted">参考教材 · <a v-if="turn.local.discussion.source.url"
                      :href="turn.local.discussion.source.url" target="_blank" rel="noopener noreferrer">{{ turn.local.discussion.source.title }}</a>
                      <span v-else>{{ turn.local.discussion.source.title }}</span>
                    </p>
                    <WorkspaceSelfCheck v-if="turn.local.discussion.preview" :preview="turn.local.discussion.preview"
                      :disabled="composerBlocked || !!currentRun || activeDiscussionPreview !== turn.local.id"
                      @select="send('变式选 ' + $event, false, turn.local.id)" />
                    <button v-if="!currentRun && latestDiscussionId === turn.local.id && !turn.local.discussion.section?.focus"
                      type="button" class="ws-btn"
                      :disabled="composerBlocked" @click="openDiscussionGoal(turn.local.discussion)">核对正式学习安排</button>
                  </template>
                  <template v-if="turn.local.reference">
                    <p v-if="!turn.local.reference.sources.length">{{ turn.local.reference.clarification || '暂未找到匹配的公开教材。' }}</p>
                    <ul v-else class="conversation-sources" aria-label="公开教材搜索结果">
                      <li v-for="source in turn.local.reference.sources" :key="source.url">
                        <a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }} ↗</a>
                        <small>{{ source.publisher }} · {{ source.language }}原文</small>
                        <p>{{ source.guide }}</p>
                      </li>
                    </ul>
                  </template>
                  <ConversationBfsDrawing v-if="turn.local.drawing" :drawing="turn.local.drawing"
                    :expanded="index === timeline.length - 1" />
                  <ConversationHuffmanExample v-else-if="turn.local.example === 'huffman'" />
                  <CircularQueueExample v-else-if="turn.local.example === 'circular_queue'" />
                  <TutoringBfsExample v-else-if="turn.local.example" :topic="turn.local.example" :expanded="index === timeline.length - 1" />
                  <ConversationProcess v-if="turn.local.process?.length" :steps="turn.local.process"
                    :open="index === timeline.length - 1" />
                </div>
              </article>
            </template>
          </div>
          <p v-if="sendState" class="conversation-reply conversation-waiting" role="status">{{ sendState }}</p>
          </div>
          <GoalCard v-if="!currentRun && goalSession?.plan" ref="conversationGoalCard" mode="confirm" conversation />
          <GoalConversation v-else-if="!currentRun" conversation />
        </section>
        <aside v-if="currentRun" id="conversation-route-panel" ref="routePanel" class="conversation-sidebar"
          tabindex="-1" aria-label="目标与路线">
          <GoalCard mode="summary" />
          <ConfirmedRoutePanel />
          <WorkspaceActivityHistory compact @result="showConversationResult" />
        </aside>
      </div>
      </div>

    <div v-if="(!requestedTask || currentRun) && (!(runtimeActive && currentRun) || showLegacyFeed)" class="conversation-composer-wrap">
      <form class="conversation-composer" aria-label="学习对话输入框" @submit.prevent="submitMessage()">
        <div v-if="helpRequest" class="conversation-help" role="alert">
          <p>继续求助会把当前题记为受助。看完讲解后，可以输入「给我一道新题」继续独立验证。</p>
          <div class="ws-actions">
            <button type="button" class="ws-btn primary" :disabled="composerBlocked" @click="confirmHelp">确认求助</button>
            <button type="button" class="ws-btn" @click="cancelHelp()">继续独立作答</button>
          </div>
        </div>
        <p v-else-if="validation?.attempt?.assisted" class="conversation-composer-note">
          本题已记为受助。可以继续作答，或输入「给我一道新题」。
        </p>
        <p v-if="composerError" class="conversation-composer-note" role="alert">{{ composerError }}
          <button v-if="currentRun && !busy && !pending" type="button" class="conversation-read-reply" @click="tasks.readCurrent">读取最新对话</button>
        </p>
        <p v-if="selectedReply" class="conversation-composer-note conversation-reply-preview">追问这条 · {{ selectedReply.student_question }}</p>
        <p v-if="currentRun" class="conversation-context">
          正在学 · {{ currentActivity?.title || currentRun.goal }}
        </p>
        <div class="conversation-input-row">
          <textarea id="learning-goal" ref="conversationInput" v-model="compose" aria-label="输入学习消息" :placeholder="placeholder"
            rows="1" maxlength="1000" @input="cancelHelp(false)" @keydown.enter="submitMessage" />
          <button class="ws-btn primary conversation-send" type="submit" aria-label="发送消息"
            :disabled="composerBlocked || !!helpRequest || !compose.trim()"><ArrowUp :size="17" /></button>
        </div>
        <div v-if="assistantMode && !validation" class="conversation-assistant-scope">
          <label>建议范围
            <select v-model="assistantSectionUid" class="ws-btn" :disabled="composerBlocked || directoryLoading" aria-label="学情建议的小节">
              <option value="" disabled>{{ directoryLoading ? '正在读取小节…' : '请选择小节' }}</option>
              <optgroup v-for="[chapter, sections] in directoryGroups" :key="chapter" :label="`第 ${chapter} 章`">
                <option v-for="section in sections" :key="section.uid" :value="section.uid">{{ section.name }}</option>
              </optgroup>
            </select>
          </label>
          <p v-if="directoryError" role="alert">小节暂不可读。<button type="button" class="ws-btn" @click="loadDirectory">重试</button></p>
          <p class="ws-muted">读取本节的本人错题、卡点和任务进度；建议不限制累计次数。关闭后继续普通对话。</p>
        </div>
        <div class="conversation-input-meta">
          <div v-if="!validation" class="conversation-tools" aria-label="对话工具">
            <button type="button" :disabled="composerBlocked" :aria-pressed="assistantMode" @click="assistantMode = !assistantMode">
              <Sparkles :size="14" />{{ assistantMode ? '已开启学情建议' : '按我的学情给建议' }}
            </button>
            <button v-if="toolSuggestions.diagram" type="button" :disabled="composerBlocked" @click="fill(toolSuggestions.diagram.question)">
              <GitBranch :size="14" />{{ toolSuggestions.diagram.label }}
            </button>
            <button type="button" :disabled="composerBlocked" @click="toolSuggestions.reference ? sendSuggestion(toolSuggestions.reference) : fill('查一下教材：')">
              <BookOpen :size="14" />查当前知识点教材
            </button>
            <label v-if="currentRun"><input v-model="relatedSources" type="checkbox" :disabled="composerBlocked" /> 参考相关资料</label>
          </div>
          <details v-if="!validation && toolSuggestions.examples.length">
            <summary>当前知识点的具体题示例</summary>
            <div class="conversation-tools">
              <button v-for="item in toolSuggestions.examples" :key="item.label" type="button" :disabled="composerBlocked"
                @click="fill(item.question)">{{ item.label }}题</button>
            </div>
          </details>
          <details v-if="!validation && toolSuggestions.checkpoints.length">
            <summary>当前方法的步骤核对模板</summary>
            <div class="conversation-tools">
              <button v-for="item in toolSuggestions.checkpoints" :key="item.label" type="button" :disabled="composerBlocked"
                @click="fill(item.question)">{{ item.label }}</button>
            </div>
          </details>
          <button v-if="currentRun && timeline.length" type="button" class="conversation-current-link" @click="showCurrentActivity">
            <ArrowDown :size="14" />当前活动
          </button>
          <span v-if="validation && !validation.attempt?.assisted && !helpRequest">独立验证中，求助前会让你确认</span>
          <span class="conversation-keyhint">Enter 发送 · Shift+Enter 换行</span>
        </div>
      </form>
    </div>
    </div>

    <Teleport to="body">
      <div v-if="drawerOpen" ref="drawerHost" class="learning-workspace-layer">
        <div class="ws-backdrop" @click="closeDrawers" />
        <DiagnosisDrawer v-if="diagnosisOpen" />
        <TaskHistoryDrawer v-else-if="historyOpen" />
      </div>
    </Teleport>
  </div>
</template>
