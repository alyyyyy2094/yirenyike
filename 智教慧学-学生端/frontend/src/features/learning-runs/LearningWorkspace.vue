<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, provide, ref, watch } from 'vue'
import { ArrowDown, ArrowRight, ArrowUp, BookOpen, GitBranch, History, ListChecks, Sparkles } from 'lucide-vue-next'
import GoalConversation from './GoalConversation.vue'
import GoalCard from './GoalCard.vue'
import LearningToolPanel from './LearningToolPanel.vue'
import CircularQueueExample from './CircularQueueExample.vue'
import ConfirmedRoutePanel from './ConfirmedRoutePanel.vue'
import ActivityWorkspace from './ActivityWorkspace.vue'
import DiagnosisDrawer from './DiagnosisDrawer.vue'
import TutoringDrawer from './TutoringDrawer.vue'
import TaskHistoryDrawer from './TaskHistoryDrawer.vue'
import WorkspaceActivityHistory from './WorkspaceActivityHistory.vue'
import LearningTutoringHistory from './LearningTutoringHistory.vue'
import LearningMarkdown from './LearningMarkdown.vue'
import TutoringBfsExample from './TutoringBfsExample.vue'
import ConversationHuffmanExample from './ConversationHuffmanExample.vue'
import { learningWorkspaceKey } from './workspaceContext'
import { useLearningWorkspace } from './useLearningWorkspace'
import { WORKSPACE_STAGES } from './workspaceStage'
import { useWorkspaceConversation } from './useWorkspaceConversation'
import './learningWorkspace.css'

const workspace = useLearningWorkspace()
provide(learningWorkspaceKey, workspace)
const {
  router, tasks, currentRun, goalSession, error, catalogError, listError, notice,
  busy, busyText, pending, loading, reading, requestedTask, resumableRun, mobileTab, stage,
  diagnosisOpen, tutoringOpen, historyOpen, closeDrawers, openHistory, selectMobileTab,
  statusLabel, currentActivity, resolving, lastResult, resultActivity, closeTutoringDrawer, relatedSources,
} = workspace

const stageIndex = computed(() => WORKSPACE_STAGES.findIndex(item => item.id === stage.value))
const stageLabel = computed(() => WORKSPACE_STAGES[stageIndex.value]?.label)
const resumeAction = computed(() => {
  const run = resumableRun.value
  if (run?.status === 'paused') return '恢复学习'
  if (run?.status === 'awaiting_confirmation') return '确认学习安排'
  return run?.next_activity_mode === 'learn' ? '继续阅读'
    : run?.next_activity_mode === 'practice' ? '继续练习'
    : run?.next_activity_mode === 'independent_check' ? '继续独立验证' : '继续当前活动'
})
const tabs = [{ id: 'chat', label: '目标' }, { id: 'route', label: '路线' }, { id: 'study', label: '学习' }] as const
const conversation = computed(() => router.currentRoute.value.query.view === 'conversation')
const conversationGoalCard = ref<InstanceType<typeof GoalCard> | null>(null)
const {
  compose, blocked: composerBlocked, error: composerError, input: conversationInput, messages: conversationMessages,
  questionCard, timeline, sessionTurns, placeholder, validation, helpRequest, selectedReply, sendState, activityExample,
  fill, send, confirmHelp, cancelHelp, canReply, selectReply, focusTutor, retryReply,
} = useWorkspaceConversation(workspace, conversation, () => conversationGoalCard.value?.confirm())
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
const drawerOpen = computed(() => diagnosisOpen.value || (!conversation.value && tutoringOpen.value) || historyOpen.value)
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
watch(conversation, active => {
  if (active && currentRun.value) void selectMobileTab('study')
})
watch(() => [tutoringOpen.value, workspace.tutoringActivityId.value], async ([open]) => {
  if (!open || !conversation.value) return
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
    if (event.key !== 'Escape' || !conversation.value) return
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
  <div ref="root" class="learning-workspace" :class="{ 'conversation-workspace': conversation }"
    :data-mobile-tab="mobileTab" :data-has-run="!!currentRun">
    <div class="ws-content">
      <header v-if="conversation" class="conversation-heading">
        <div class="conversation-heading-inner">
          <h1 tabindex="-1">学习对话</h1>
          <div class="workspace-header-actions">
            <button v-if="currentRun" ref="routeToggle" class="ws-btn conversation-route-toggle"
              aria-controls="conversation-route-panel" :aria-expanded="mobileTab === 'route'" @click="showConversationRoute">
              <ListChecks :size="15" />{{ mobileTab === 'route' ? '收起路线' : '路线' }}
            </button>
            <button class="ws-btn" @click="openHistory"><History :size="14" />历史任务</button>
          </div>
        </div>
      </header>
      <div :class="{ 'conversation-scroll': conversation }">
      <header v-if="!conversation" class="ws-topbar">
        <div>
          <h1 tabindex="-1">{{ currentRun ? (stage === 'ended' ? '已结束的学习任务' : stage === 'complete' ? '学习结果' : '专注当前学习') : '学习工作台' }}</h1>
          <p class="ws-subtitle">{{ currentRun?.goal || goalSession?.original_goal || '说出想学的内容，核对范围后开始。' }}</p>
        </div>
        <div class="workspace-header-actions">
          <button class="ws-btn" @click="openHistory"><History :size="14" />历史任务</button>
        </div>
      </header>

      <ol v-if="!conversation && stage !== 'ended'" class="ws-stage-rail" aria-label="学习阶段">
        <li v-for="(item, index) in WORKSPACE_STAGES" :key="item.id" :aria-current="stage === item.id ? 'step' : undefined" :class="{ active: stage === item.id, done: stageIndex > index }">
          <span class="stage-index">{{ index + 1 }}</span>
          <div><strong>{{ item.label }}</strong><small>{{ item.hint }}</small></div>
        </li>
      </ol>
      <p v-if="!conversation && stageLabel" class="ws-stage-compact">当前：{{ stageLabel }}</p>

      <p v-if="error" class="ws-note ws-danger" role="alert">{{ error }}</p>
      <div v-if="catalogError || listError" class="ws-note" role="alert">
        <p v-if="catalogError">{{ catalogError }}</p><p v-if="listError">{{ listError }}</p>
        <button :disabled="busy || loading || reading" @click="tasks.load">重新读取目录和列表</button>
      </div>
      <p v-if="notice" class="ws-note" role="status">{{ notice }}</p>
      <p v-if="busy && !conversation" class="ws-note" role="status">{{ busyText }}</p>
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

      <div v-else-if="conversation && (currentRun || !requestedTask)" class="conversation-grid">
        <section class="conversation-thread" aria-label="学习对话">
          <div v-if="!currentRun && !goalOriginal && !resolving && !timeline.length" class="conversation-welcome">
            <span class="conversation-avatar"><Sparkles :size="21" /></span>
            <div>
              <h2>今天想学什么？</h2>
              <p>说一个目标，我们一起读教材、做练习，再用新题验证。</p>
            </div>
          </div>
          <div v-if="!currentRun && !goalOriginal && !resolving && !timeline.length" class="example-chips conversation-starters" aria-label="示例目标">
            <button v-for="example in ['带我手推图的 BFS', '带我复习树的遍历']" :key="example"
              type="button" :disabled="composerBlocked" @click="fill(example)">{{ example }}</button>
          </div>
          <div v-if="!currentRun && resumableRun && !goalSession" class="ws-card resume-task">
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
          <div ref="conversationMessages" class="conversation-feed">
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
                  <LearningMarkdown v-if="turn.local.reply" :content="turn.local.reply" />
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
                  <ConversationHuffmanExample v-if="turn.local.example === 'huffman'" />
                  <CircularQueueExample v-else-if="turn.local.example === 'circular_queue'" />
                  <TutoringBfsExample v-else-if="turn.local.example" :topic="turn.local.example" :expanded="index === timeline.length - 1" />
                </div>
              </article>
            </template>
          </div>
          <p v-if="sendState" class="conversation-reply conversation-waiting" role="status">{{ sendState }}</p>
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
          <div v-if="currentRun" ref="questionCard" class="conversation-activity">
            <ActivityWorkspace conversation />
          </div>
          <GoalCard v-else-if="goalSession?.plan" ref="conversationGoalCard" mode="confirm" conversation />
          <GoalConversation v-else conversation />
        </section>
        <aside v-if="currentRun" id="conversation-route-panel" ref="routePanel" class="conversation-sidebar"
          tabindex="-1" aria-label="目标与路线">
          <GoalCard mode="summary" />
          <ConfirmedRoutePanel />
          <WorkspaceActivityHistory compact @result="showConversationResult" />
        </aside>
      </div>

      <div v-else-if="!requestedTask && !currentRun" class="ws-grid discover">
        <section class="ws-col conversation-col">
          <section v-if="resumableRun && !goalSession?.plan" class="ws-card resume-task" aria-label="继续上次学习">
            <div>
              <p class="ws-eyebrow">继续上次学习 · {{ statusLabel(resumableRun) }}</p>
              <h2>{{ resumableRun.goal }}</h2>
            </div>
            <button class="ws-btn primary" @click="tasks.open(resumableRun)">{{ resumeAction }}<ArrowRight :size="14" /></button>
          </section>
          <GoalCard v-if="goalSession?.plan" mode="confirm" />
          <GoalConversation v-else />
          <LearningToolPanel />
        </section>
      </div>

      <div v-else-if="currentRun" class="ws-grid execute">
        <aside class="ws-col side-col" aria-label="目标与路线">
          <GoalCard mode="summary" />
          <ConfirmedRoutePanel />
        </aside>
        <section class="ws-col activity-col" aria-label="学习活动">
          <ActivityWorkspace />
        </section>
      </div>
      </div>

    <div v-if="conversation && (!requestedTask || currentRun)" class="conversation-composer-wrap">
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
        <div class="conversation-input-row">
          <textarea id="learning-goal" ref="conversationInput" v-model="compose" aria-label="输入学习消息" :placeholder="placeholder"
            rows="1" maxlength="1000" @input="cancelHelp(false)" @keydown.enter="submitMessage" />
          <button class="ws-btn primary conversation-send" type="submit" aria-label="发送消息"
            :disabled="composerBlocked || !!helpRequest || !compose.trim()"><ArrowUp :size="17" /></button>
        </div>
        <div class="conversation-input-meta">
          <div v-if="!validation" class="conversation-tools" aria-label="对话工具">
            <button type="button" :disabled="composerBlocked" @click="sendSuggestion(activityExample ? '能给我画图吗' : '画一张 BFS 图')">
              <GitBranch :size="14" />{{ activityExample ? '看示例图' : '看 BFS 图' }}
            </button>
            <button type="button" :disabled="composerBlocked" @click="sendSuggestion(activityExample || currentRun ? '查一下教材' : '查 BFS 教材')">
              <BookOpen :size="14" />查教材
            </button>
            <label v-if="currentRun"><input v-model="relatedSources" type="checkbox" :disabled="composerBlocked" /> 参考相关资料</label>
          </div>
          <button v-if="currentRun && timeline.length" type="button" class="conversation-current-link" @click="showCurrentActivity">
            <ArrowDown :size="14" />当前活动
          </button>
          <span v-if="validation && !validation.attempt?.assisted && !helpRequest">独立验证中，求助前会让你确认</span>
        </div>
      </form>
    </div>
    </div>

    <nav v-if="currentRun && !conversation" class="ws-mobile-tabs" aria-label="工作台视图">
      <button v-for="tab in tabs" :key="tab.id" :aria-pressed="mobileTab === tab.id" :class="{ active: mobileTab === tab.id }" @click="selectMobileTab(tab.id)">
        {{ tab.label }}
      </button>
    </nav>

    <Teleport to="body">
      <div v-if="drawerOpen" ref="drawerHost" class="learning-workspace-layer">
        <div class="ws-backdrop" @click="closeDrawers" />
        <DiagnosisDrawer v-if="diagnosisOpen" />
        <TutoringDrawer v-else-if="tutoringOpen" />
        <TaskHistoryDrawer v-else-if="historyOpen" />
      </div>
    </Teleport>
  </div>
</template>
