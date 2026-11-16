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
import TutoringBfsExample from './TutoringBfsExample.vue'
import ConversationBfsDrawing from './ConversationBfsDrawing.vue'
import ConversationHuffmanExample from './ConversationHuffmanExample.vue'
import { learningWorkspaceKey } from './workspaceContext'
import { useLearningWorkspace } from './useLearningWorkspace'
import { useWorkspaceConversation } from './useWorkspaceConversation'
import './learningWorkspace.css'

const workspace = useLearningWorkspace()
provide(learningWorkspaceKey, workspace)
const {
  router, tasks, currentRun, goalSession, error, catalogError, listError, notice,
  busy, busyText, pending, loading, reading, requestedTask, resumableRun, mobileTab,
  diagnosisOpen, tutoringOpen, historyOpen, closeDrawers, openHistory, selectMobileTab,
  currentActivity, resolving, lastResult, resultActivity, closeTutoringDrawer, relatedSources, statusLabel,
  studyNavigation, studyNavigationLoading, studyNavigationError, chooseStudySection,
} = workspace

const studySectionLabels: Record<string, string> = {
  verified: '已独立验证', in_progress: '进行中', observed_difficulty: '观察到困难',
  pending_verification: '待独立验证', unevaluated: '尚未评估',
}

const goalTitle = computed(() => currentRun.value?.goal || goalSession.value?.original_goal || '学习对话')
const starters = [
  { goal: '带我手推图的 BFS', title: '手推 BFS', desc: '从一张小图开始，跟一遍队列和访问顺序' },
  { goal: '带我复习树的遍历', title: '树的遍历', desc: '先序、中序、后序分别怎么走' },
  { goal: '带我复习哈夫曼树', title: '哈夫曼树', desc: '建树、带权路径长度与编码' },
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
  fill, send, confirmHelp, cancelHelp, canReply, selectReply, focusTutor, retryReply, copilotMode, openCopilotProposal,
} = useWorkspaceConversation(workspace, () => conversationGoalCard.value?.confirm())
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
            <button class="ws-btn" @click="openHistory"><History :size="14" />历史</button>
          </div>
        </div>
      </header>
      <div class="conversation-scroll">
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
          <h2>{{ studyNavigation.chapter_name || '课程导航' }}<template v-if="studyNavigation.section"> · {{ studyNavigation.section.section_name }}</template></h2>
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
          <div v-if="!currentRun && !goalOriginal && !resolving && !timeline.length" class="conversation-welcome">
            <span class="conversation-avatar"><Sparkles :size="21" /></span>
            <div>
              <h2>今天想学什么？</h2>
              <p>说一个目标，我们一起读教材、做练习，再用新题验证。</p>
            </div>
          </div>
          <div v-if="!currentRun && !goalOriginal && !resolving && !timeline.length" class="conversation-starters" aria-label="示例目标">
            <button v-for="item in starters" :key="item.goal" type="button" :disabled="composerBlocked"
              @click="fill(item.goal)">
              <strong>{{ item.title }}</strong>
              <span>{{ item.desc }}</span>
            </button>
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
          <div v-if="currentRun" ref="questionCard" class="conversation-activity">
            <ActivityWorkspace conversation />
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
                  <p v-if="turn.local.copilot">{{ turn.local.reply }}</p>
                  <LearningMarkdown v-else-if="turn.local.reply" :content="turn.local.reply" />
                  <button v-if="turn.local.proposal" type="button" class="ws-btn" :disabled="composerBlocked"
                    @click="openCopilotProposal(turn.local.proposal)">
                    {{ turn.local.proposal.kind === 'resume' ? '继续已有任务' : '核对正式学习安排' }}
                  </button>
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

    <div v-if="!requestedTask || currentRun" class="conversation-composer-wrap">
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
        <div class="conversation-input-meta">
          <div v-if="!validation" class="conversation-tools" aria-label="对话工具">
            <button type="button" :disabled="composerBlocked" @click="sendSuggestion(activityExample ? '能给我画图吗' : '画一张 BFS 图')">
              <GitBranch :size="14" />{{ activityExample ? '看示例图' : '看 BFS 图' }}
            </button>
            <button type="button" :disabled="composerBlocked" @click="sendSuggestion(activityExample || currentRun ? '查一下教材' : '查 BFS 教材')">
              <BookOpen :size="14" />查教材
            </button>
            <button type="button" class="ws-btn" :aria-pressed="copilotMode" :disabled="composerBlocked"
              @click="copilotMode = !copilotMode">{{ copilotMode ? '切回正式学习' : '问学习副驾' }}</button>
            <label v-if="currentRun"><input v-model="relatedSources" type="checkbox" :disabled="composerBlocked" /> 参考相关资料</label>
          </div>
          <div v-if="copilotMode && !validation" class="conversation-tools" aria-label="步骤核对模板">
            <button type="button" :disabled="composerBlocked"
              @click="fill('核对步骤 BFS\n边：A-B,A-C,B-D,C-D\n起点：A\n邻点 A：C,B\n第3步：C')">填入 BFS 核对模板</button>
            <button type="button" :disabled="composerBlocked"
              @click="fill('核对步骤 循环队列\n容量：3\n操作：1,2,出队,4\n第4步：front=1,rear=0,count=2')">填入循环队列核对模板</button>
            <button type="button" class="aly-btn"
              @click="fill('核对步骤 中序遍历\n根：A\n孩子 A：B,C\n孩子 B：空,D\n第2步：节点=B；栈=[A,B]；已访问=空')">填入中序遍历核对模板</button>
          </div>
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
