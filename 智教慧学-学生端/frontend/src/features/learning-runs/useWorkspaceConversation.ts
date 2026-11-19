import { computed, nextTick, onScopeDispose, ref, watch } from 'vue'
import { learningRunsApi, type LearningActivity, type LearningTutoring } from '@/api/learningRuns'
import type { CopilotProposal } from '@/api/learningCopilot'
import { assistantApi } from '@/api/learningAssistant'
import { studyPlanApi } from '@/api/studyPlan'
import type { CoachingTurn } from '@/api/learningCoaching'
import type { DiscussionTurn } from '@/api/learningDiscussion'
import { askWorkspace, readWorkspace, transitionWorkspace, linkWorkspaceAssistant, type WorkspaceArtifact, type WorkspaceFocus, type ProblemAnswer } from '@/api/workspaceConversation'
import type { AssistantTurn } from '@/api/learningAssistant'
import { findReference, type ReferenceResult } from '@/api/learningTools'
import { resolveDrawing, type DrawingResult } from '@/api/learningDrawing'
import { useAuthStore } from '@/stores/auth'
import { accountStorageKey, isCurrentAccount, accountSnapshot } from '@/utils/accountSession'
import { conversationAnswer, conversationIntent, exampleSubject, explicitDrawing, learningSupportRequest } from './conversationIntent'
import {
  answerProcess, drawingProcess, exampleProcess, helpProcess, nextProcess, practiceProcess,
  readProcess, referenceProcess, type ProcessStep,
} from './conversationProcess'
import { matchesTutoringMode, tutoringAvailability, tutoringMode } from './tutoringFeedback'
import type { LearningWorkspaceContext } from './useLearningWorkspace'

type LocalTurn = {
  id: string
  at: string
  text: string
  reply?: string
  reference?: ReferenceResult
  example?: 'queue' | 'discovery' | 'huffman' | 'circular_queue'
  drawing?: DrawingResult
  process?: ProcessStep[]
  copilot?: boolean
  proposal?: CopilotProposal
  assistantId?: string
  assistantRevision?: number
  assistantScope?: { courseId: number; question: string; options: { section_uid: string; section_name: string }[] }
  coaching?: CoachingTurn
  discussion?: DiscussionTurn
  assistant?: AssistantTurn
  problem?: ProblemAnswer
}

function coachingEntry(turn: CoachingTurn): LocalTurn {
  return { id: turn.id, at: turn.created_at, text: turn.message, reply: turn.reply, coaching: turn }
}

function artifactEntry(artifact: WorkspaceArtifact): LocalTurn {
  const entry = { id: artifact.id, at: artifact.created_at, text: artifact.message }
  if (artifact.type === 'drawing') {
    const result = artifact.result
    return { ...entry, reply: result.status === 'clarify' ? result.clarification : result.reply,
      ...(result.status === 'ok' ? { drawing: result } : {}), process: drawingProcess(result.status) }
  }
  if (artifact.type === 'problem_answer') return { ...entry, reply: artifact.result.reply, problem: artifact.result }
  if (artifact.type === 'assistant') return { ...entry, assistant: artifact.result }
  const { reply, proposal, sources } = artifact.result
  return { ...entry, reply, proposal: proposal ?? undefined, copilot: true,
    ...(sources.length ? { reference: { sources } } : {}) }
}

function mergeHistory<T extends { id: string }>(saved: T[], visible: T[], requested: Set<string>) {
  const result = new Map(saved.map(turn => [turn.id, turn]))
  for (const turn of visible) if (!requested.has(turn.id)) result.set(turn.id, turn)
  return [...result.values()]
}

export function useWorkspaceConversation(ws: LearningWorkspaceContext,
  confirmGoal: () => Promise<void> | undefined) {
  const {
    currentRun, currentActivity, resultActivity, lastResult, view, goal, goalSession, courseId,
    resolving, clarificationAnswer, disabled, sourceLoading, sourceBlocked, busy, reading, resultLoading, pending,
    requestedTask, startSession, restoreSession, restoreGoalInput, clarify, tasks, activityOptions, tutorsFor, tutorDisabled,
    followup, retryTutoring, relatedSources, tutoringActivity, closeTutoringDrawer, selectMobileTab,
  } = ws
  const auth = useAuthStore()
  const assistantMode = ref(ws.router.currentRoute.value.query.assistant_mode === '1')
  const assistantSectionUid = ref('')
  const assistantProbeId = ref<string>()
  const draft = ref('')
  const local = ref<LocalTurn[]>([])
  const discussion = ref<DiscussionTurn[]>([])
  const coaching = ref<CoachingTurn[]>([])
  const artifacts = ref<WorkspaceArtifact[]>([])
  const workspaceFocus = ref<WorkspaceFocus | null>(null)
  const historyFailed = ref(false)
  let historyRead = 0
  let workspaceRequest: { signature: string; id: string } | undefined
  const error = ref('')
  const sendingText = ref('')
  const sendState = ref('')
  const selectedReply = ref<LearningTutoring>()
  const selectedActivityId = ref('')
  const input = ref<HTMLTextAreaElement | null>(null)
  const messages = ref<HTMLElement | null>(null)
  const questionCard = ref<HTMLElement | null>(null)
  const context = computed(() => currentRun.value?.id ?? (!requestedTask.value && courseId.value ? 'goal:' + courseId.value : ''))
  const storageKey = () => context.value ? accountStorageKey('workspace-conversation:v1:' + context.value) : null
  let generation = 0
  onScopeDispose(() => { generation++; historyRead++ })

  watch([context, () => auth.token], ([currentContext, token], previous) => {
    generation++
    const firstCourseLoad = !previous?.[0] && previous?.[1] === token && currentContext.startsWith('goal:')
    if (!firstCourseLoad || !draft.value.trim()) draft.value = !currentRun.value ? goal.value : ''
    error.value = ''
    sendingText.value = ''
    sendState.value = ''
    selectedReply.value = undefined
    selectedActivityId.value = ''
    local.value = []
    discussion.value = []
    coaching.value = []
    artifacts.value = []
    workspaceFocus.value = null
    historyFailed.value = false
    workspaceRequest = undefined
    assistantSectionUid.value = currentRun.value?.confirmed_goal?.plan.scope.section_uid ?? ''
    assistantProbeId.value = undefined
    if (previous && previous[1] !== token) assistantMode.value = false
    try {
      const key = storageKey()
      const history = JSON.parse(key ? sessionStorage.getItem(key) ?? '[]' : '[]')
      if (Array.isArray(history)) local.value = history.slice(-30)
    } catch { /* 仍可读取服务端保存的辅导和任务。 */ }
  }, { immediate: true, flush: 'sync' })

  const records = computed(() => currentRun.value?.tutorings ?? [])
  const activeDiscussionPreview = computed(() => discussion.value[discussion.value.length - 1]?.active_preview)
  const latestDiscussionId = computed(() => discussion.value[discussion.value.length - 1]?.id)
  const timeline = computed(() => [
    ...records.value.map(record => ({ id: record.id, at: record.created_at, record, local: null })),
    ...[...local.value, ...coaching.value.map(coachingEntry), ...artifacts.value.map(artifactEntry)].map(turn =>
      ({ id: turn.id, at: turn.at, record: null, local: turn })),
    ...discussion.value.map(turn => ({ id: turn.id, at: turn.created_at, record: null, local: {
      id: turn.id, at: turn.created_at, text: turn.message, reply: turn.reply, discussion: turn,
    } as LocalTurn })),
  ].sort((a, b) => a.at.localeCompare(b.at)))
  const clarifying = computed(() => {
    const session = goalSession.value
    if (!session || session.confirmed || session.pending || currentRun.value) return false
    const reason = session.plan?.scope.reason
    return session.status === 'clarify' && !session.plan || reason === 'sequence_ambiguous' || reason === 'section_unlocated'
  })
  const sessionTurns = computed(() => currentRun.value ? [] : goalSession.value?.turns ?? [])
  watch(goal, value => {
    if (!currentRun.value && !requestedTask.value) draft.value = value
  })
  const blocked = computed(() => !!sendingText.value || disabled.value || resultLoading.value || resolving.value
    || sourceLoading.value || (!!requestedTask.value && !currentRun.value))
  const activeQuestion = computed(() => {
    const activity = currentActivity.value
    return activity?.attempt?.status === 'open' && currentRun.value?.status === 'active' ? activity : null
  })
  const validation = computed(() => activeQuestion.value?.mode === 'independent_check' ? activeQuestion.value : null)
  const coachingReceipt = computed(() => {
    const receipt = lastResult.value?.receipt
    const family = resultActivity.value?.diagnostic_check
    const method = currentRun.value?.confirmed_goal?.plan.method
    if (receipt?.status === 'synced' && receipt.correct === false && !activeQuestion.value
      && (resultActivity.value?.checkpoint_method || family === 'bfs' || (family === 'tree' && method === 'inorder'))) return receipt.id
    return null
  })
  const receiptTurns = computed(() => coaching.value.filter(turn => turn.attempt_id === coachingReceipt.value))
  const latestCoaching = computed(() => receiptTurns.value[receiptTurns.value.length - 1])
  const activeCoachingPreview = computed(() => latestCoaching.value?.focus === 'preview'
    ? receiptTurns.value.filter(turn => turn.preview).slice(-1)[0]?.id
    : undefined)

  async function loadHistory() {
    const run = currentRun.value
    const course = run?.course_id ?? courseId.value
    const request = ++historyRead
    historyFailed.value = false
    if (!course || (!run && requestedTask.value)) return
    if (validation.value && !validation.value.attempt?.assisted) {
      discussion.value = []; coaching.value = []; artifacts.value = []; workspaceFocus.value = null
      return
    }
    const discIds = new Set(discussion.value.map(turn => turn.id))
    const coachIds = new Set(coaching.value.map(turn => turn.id))
    const artifactIds = new Set(artifacts.value.map(turn => turn.id))
    const focusAtStart = workspaceFocus.value
    try {
      const result = await readWorkspace(course, run?.id)
      if (request !== historyRead) return
      discussion.value = mergeHistory(result.discussion, discussion.value, discIds)
      coaching.value = mergeHistory(result.coaching, coaching.value, coachIds)
      artifacts.value = mergeHistory(result.artifacts, artifacts.value, artifactIds)
      if (workspaceFocus.value === focusAtStart) workspaceFocus.value = result.focus
    } catch {
      if (request === historyRead) historyFailed.value = true
    }
  }
  watch([courseId, () => currentRun.value?.id, requestedTask, () => auth.token,
    () => validation.value?.id, () => validation.value?.attempt?.assisted], loadHistory, { immediate: true })
  const helpRequest = ref<{ activityId: string; text: string }>()
  watch([context, () => currentActivity.value?.id], () => {
    helpRequest.value = undefined
    selectedReply.value = undefined
    selectedActivityId.value = ''
  })

  const activityExample = computed(() => {
    const binding = currentRun.value?.confirmed_goal?.plan
    if (binding?.method === 'bfs') return 'bfs'
    if (binding?.method === 'huffman_code' || /^5\.6\s/.test(binding?.scope.section_name ?? '')) return 'huffman'
    if (/^3\.3\s/.test(binding?.scope.section_name ?? '')) return 'circular_queue'
    if (!binding?.method && /^6\.3\s/.test(binding?.scope.section_name ?? currentRun.value?.goal ?? '')) return 'bfs'
    return exampleSubject(currentRun.value?.goal ?? goalSession.value?.original_goal ?? '')
  })
  const placeholder = computed(() => {
    if (assistantMode.value) return '说说你遇到的困难，助手会先读取本节学情再给建议…'
    if (!currentRun.value) return clarifying.value ? '补充你的学习范围…' : '贴一道题、问知识点，或说出学习目标…'
    if (activeQuestion.value && !lastResult.value) return '输入答案，或说说你卡在哪一步…'
    if (coachingReceipt.value) return '问这题哪里错、要一道变式，或继续学习…'
    if (lastResult.value) return '追问刚才的答案，或继续下一题…'
    return '问当前内容、看图演算，或说「继续」…'
  })

  function addTurn(text: string, result: Omit<LocalTurn, 'id' | 'at' | 'text'>, at: string) {
    local.value = [...local.value, { id: crypto.randomUUID(), at, text, ...result }].slice(-30)
    try {
      const key = storageKey()
      if (key) sessionStorage.setItem(key, JSON.stringify(local.value))
    } catch { /* 存储失败时仍显示当前对话。 */ }
  }

  function showMessages(waiting = false) {
    void nextTick(() => {
      const latest = messages.value?.querySelector('.conversation-messages')?.lastElementChild
      const target = waiting ? messages.value?.querySelector('.conversation-waiting')
        : latest
      target?.scrollIntoView({ block: 'start' })
    })
  }
  function showActivity() {
    void nextTick(() => questionCard.value?.scrollIntoView({ block: 'start' }))
  }
  function fill(text: string) {
    draft.value = text
    input.value?.focus()
  }

  function tutorActivity() {
    const run = currentRun.value
    if (!run) return null
    if (validation.value) return validation.value
    const selected = run.activities.find(item => item.id === selectedActivityId.value)
    if (selected && tutoringMode(run, selected)) return selected
    return resultActivity.value ?? currentActivity.value ?? [...run.activities].reverse().find(item => item.attempt?.status === 'synced') ?? null
  }

  async function ask(activity: LearningActivity, text: string) {
    const run = currentRun.value
    const mode = run && tutoringMode(run, activity)
    if (!mode || !run) {
      error.value = activity.answer_format === 'fields' && activity.attempt?.answer_saved
        ? '可以回看这道填空题的规则解析，也可以输入「查教材」。'
        : '请先进入当前活动，再问这一步。'
      return false
    }
    if (tutorDisabled(activity.id)) {
      error.value = tutoringAvailability(run, activity.id) || '当前操作未结束，请稍后再发。'
      return false
    }
    const compatible = tutorsFor(activity.id).filter(record => matchesTutoringMode(record, activity, mode))
    if (compatible.some(row => row.status === 'pending' && Date.parse(row.created_at) + 90_000 > Date.now())) {
      error.value = '上一条辅导正在生成，可以读取最新对话。'
      return false
    }
    const parent = compatible.find(record => record.id === selectedReply.value?.id)
      ?? [...compatible].reverse().find(record => record.status === 'completed' && record.result)
    const result = parent ? await followup(parent, text) : await tasks.tutor(
      activity.attempt?.id ?? activity.id, activity.attempt ? 'attempts' : 'activities',
      mode === 'hint' ? 'hint' : 'explanation', text, relatedSources.value)
    if (result) {
      selectedReply.value = undefined
      selectedActivityId.value = ''
    }
    return !!result
  }

  async function openActivity() {
    closeTutoringDrawer()
    const run = await tasks.enter()
    if (run && run.status === 'active' && run.current_activity_id && !view.value && !pending.value) {
      // 服务端可能在发现已曝光验证题后返回新的活动。只读取实际当前活动。
      return await tasks.enter()
    }
    return run
  }

  async function nextActivity() {
    const run = currentRun.value
    const activity = currentActivity.value
    if (!run) return false
    selectedReply.value = undefined
    selectedActivityId.value = ''
    if (run.status === 'paused') {
      if (!await tasks.control('resume')) return false
      return !!await openActivity()
    }
    if (run.status === 'awaiting_confirmation') {
      if (!await tasks.control('confirm')) return false
      return !!await openActivity()
    }
    if (run.status !== 'active' || !activity) {
      error.value = '当前任务没有下一项活动，可以查看学习结果或开始新目标。'
      return false
    }
    if (activeQuestion.value) {
      if (validation.value?.attempt?.assisted && validation.value.attempt.id) {
        const replaced = await tasks.replaceAssistedCheck(validation.value.attempt.id)
        if (!replaced) return false
        if (replaced.status === 'active') await openActivity()
        return true
      }
      if (!view.value || lastResult.value) return !!await openActivity()
      error.value = '请先作答。选择题可以直接输入「我选 B」。'
      return false
    }
    if (view.value?.activityId === activity.id && activity.mode === 'learn') {
      error.value = '读完后说「我读完了」，就可以继续。'
      return false
    }
    return !!await openActivity()
  }

  async function send(text = draft.value, confirmedHelp = false, discussionPreviewId?: string, coachingPreviewId?: string) {
    text = text.trim()
    if (!text || blocked.value) return
    let account: ReturnType<typeof accountSnapshot>
    try { account = accountSnapshot() } catch { return }
    const started = generation
    const current = () => started === generation && isCurrentAccount(account)
    const submittedDraft = draft.value
    const turnAt = new Date().toISOString()
    const run = currentRun.value
    const activity = currentActivity.value
    const hasQuestion = !!activeQuestion.value && view.value?.activityId === activity?.id && !lastResult.value
    const form = view.value?.content.external_exercise?.form
    const answer = hasQuestion ? conversationAnswer(text, activityOptions.value.map(option => option.key),
      view.value?.content.answer_fields?.length ?? 0,
      form === 'circular_trace' || form === 'tree_order' || view.value?.content.field_input === 'integer') : undefined
    const intent = conversationIntent(text)
    const drawing = explicitDrawing(text)
    const example = intent === 'example' ? exampleSubject(text) ?? activityExample.value : undefined
    const target = tutorActivity()
    const personalSupport = !answer && !activeQuestion.value && !coachingReceipt.value && !sourceBlocked.value
      && !clarifying.value && !goalSession.value?.pending && !discussionPreviewId && !coachingPreviewId
      && intent === 'question' && learningSupportRequest(text)
    error.value = ''
    const assistant = assistantMode.value && !discussionPreviewId && !coachingPreviewId
      ? { section_uid: assistantSectionUid.value, previous_probe: assistantProbeId.value } : undefined
    if (assistant && (!assistant.section_uid || validation.value)) {
      error.value = validation.value ? '请先完成当前独立验证，再生成学情建议。' : '请先选择本次建议的小节。'
      return
    }
    if (!confirmedHelp && validation.value && !validation.value.attempt?.assisted && (
      intent === 'help' || intent === 'reference' || !!example || drawing ||
      (intent === 'question' && !answer && target?.id === validation.value.id)
    )) {
      helpRequest.value = { activityId: validation.value.id, text }
      return
    }
    helpRequest.value = undefined
    sendingText.value = text
    sendState.value = '正在处理…'
    if (run) await selectMobileTab('study')
    if (!current()) return
    try {
      let sent = false
      let next = false
      let localReply: Omit<LocalTurn, 'id' | 'at' | 'text'> | undefined
      let response: Awaited<ReturnType<typeof askWorkspace>> | undefined
      const course = run?.course_id ?? courseId.value
      if (course && (assistant || (!personalSupport && !answer && !activeQuestion.value && !sourceBlocked.value
        && !clarifying.value && !goalSession.value?.pending
        && (drawing || ['question', 'practice', 'example', 'help'].includes(intent)
          || (intent === 'next' && /^(?:给|来|换|再来|再做).*题/.test(text)) || discussionPreviewId)))) {
        const request = { course_id: course, message: text, run_id: run?.id,
          attempt_id: assistant ? undefined : coachingReceipt.value ?? undefined,
          activity_id: activity?.id, preview_id: discussionPreviewId,
          coaching_preview_id: coachingPreviewId, assistant }
        const signature = JSON.stringify(request)
        if (workspaceRequest?.signature !== signature) {
          workspaceRequest = { signature, id: crypto.randomUUID() }
        }
        if (assistant) { sendState.value = '正在核对本人学习证据并选择工具…'; showMessages(true) }
        response = await askWorkspace({ ...request, request_id: workspaceRequest.id })
        if (!current()) return
        workspaceRequest = undefined
      }
      if (response?.kind === 'discussion') {
        if ('turn' in response) {
          const turn = response.turn
          discussion.value = [...discussion.value.filter(entry => entry.id !== turn.id), turn]
        } else localReply = { reply: response.reply }
        sent = true
      } else if (response?.kind === 'coaching') {
        const turn = response.turn
        coaching.value = [...coaching.value.filter(entry => entry.id !== turn.id), turn]
        workspaceFocus.value = { run_id: run?.id ?? null, attempt_id: turn.attempt_id, goal_session_id: null }
        sent = true
      } else if (response?.kind === 'artifact') {
        const artifact = response.artifact
        artifacts.value = [...artifacts.value.filter(entry => entry.id !== artifact.id), artifact].slice(-24)
        sent = true
      } else if (response?.kind === 'goal') {
        const session = response.goal_session
        workspaceFocus.value = { goal_session_id: session.id, run_id: null, attempt_id: null }
        await restoreSession(session.id)
        sent = session.status !== 'failed'
      } else if (answer) {
        selectedReply.value = undefined
        selectedActivityId.value = ''
        sent = !!await tasks.submit(answer)
        if (sent) localReply = { reply: '已提交作答。', process: answerProcess() }
        next = sent
      } else if (personalSupport && courseId.value) {
        sendState.value = '正在核对课程范围和本人学习证据…'
        const scope = await learningRunsApi.resolveTarget({ course_id: courseId.value, goal: text })
        if (!current()) return
        const sections = [...new Set(scope.candidates.map(candidate => candidate.section_uid).filter(Boolean))]
        if (sections.length !== 1) {
          const status = await studyPlanApi.courseStatus(courseId.value)
          if (!current()) return
          localReply = { reply: scope.message || '请先确认本次补练的小节。', assistantId: crypto.randomUUID(),
            assistantScope: { courseId: courseId.value, question: text,
              options: status.chapters.flatMap(chapter => chapter.sections).map(section => ({ section_uid: section.section_uid, section_name: section.section_name })) } }
          sent = true
        } else {
          const id = crypto.randomUUID()
          // 请求前保存回执位置。刷新只能读回结果，不会自动重复模型调用。
          addTurn(text, { assistantId: id }, turnAt)
          showMessages(true)
          try {
            await assistantApi.ask({ request_id: id, course_id: courseId.value, section_uid: sections[0]!, question: text })
          } finally {
            if (current()) {
              local.value = local.value.map(turn => turn.assistantId === id ? { ...turn, assistantRevision: 1 } : turn)
              try { const key = storageKey(); if (key) sessionStorage.setItem(key, JSON.stringify(local.value)) } catch { /* 可重读服务端回执。 */ }
            }
          }
          if (!current()) return
          if (draft.value === submittedDraft) draft.value = ''
          return
        }
      } else if (intent === 'reference' || intent === 'example' || drawing) {
        if ((intent === 'reference' || example || drawing) && validation.value && !validation.value.attempt?.assisted) {
          if (!await tasks.help() || !current()) return
        }
        if (drawing) {
          sendState.value = '学习助手正在读图…'
          showMessages(true)
          const result = await resolveDrawing({
            message: text,
            ...(run ? { run_id: run.id } : {}),
            ...(activity ? { activity_id: activity.id } : {}),
          })
          localReply = result.status === 'clarify' ? { reply: result.clarification, process: drawingProcess(result.status) }
            : result.status === 'rejected' ? { reply: result.reply, process: drawingProcess(result.status) }
              : { reply: result.reply, drawing: result, process: drawingProcess(result.status) }
          sent = true
        } else if (intent === 'reference') {
          sendState.value = '正在查找公开教材…'
          showMessages(true)
          const topic = /^(?:请)?(?:(?:帮我|给我)?(?:查找|查一下|查一查|查|搜|找|看看|看一下)(?:一下)?|参考)(?:本节|这节|的|一下|一下本节)*(?:教材|参考资料|公开资料)$/.test(text.replace(/[。！!？?]+$/, ''))
            ? run?.confirmed_goal?.plan.scope.section_name ?? run?.goal ?? goalSession.value?.plan?.scope.section_name ?? '' : text
          if (!topic) { error.value = '请说一下要查的知识点，例如「查一下 BFS 的教材」。'; return }
          localReply = { reference: await findReference(topic.slice(0, 120)), process: referenceProcess() }
        } else if (example === 'bfs') {
          localReply = {
            reply: '这张示例图从 A 开始。试着跟踪队列，留意 D 第一次入队后，另一个邻点再次遇到 D 时会发生什么。',
            example: 'discovery',
            process: exampleProcess('BFS 图'),
          }
        } else if (example === 'huffman') {
          localReply = { reply: '用四个字符走一遍。每一步取出权值最小的两个结点合并，直到得到整棵树。', example, process: exampleProcess('哈夫曼树') }
        } else if (example === 'circular_queue') {
          localReply = { example, process: exampleProcess('循环队列') }
        } else {
          localReply = { reply: '想看 BFS 遍历图，还是哈夫曼树？你可以说「画一张 BFS 图」或「画一棵哈夫曼树」。', process: exampleProcess('待确认') }
        }
        sent = true
      } else if (!run) {
        if (intent === 'next' && !goalSession.value?.plan && ws.resumableRun.value) {
          await tasks.open(ws.resumableRun.value)
          return
        }
        if (!courseId.value || sourceBlocked.value || goalSession.value?.pending) {
          error.value = '请先核对学习来源，或读取上次提交的目标。'
          return
        }
        if (goalSession.value?.plan && intent === 'next') {
          if (goalSession.value.confirmed || goalSession.value.plan.reading_offer || clarifying.value) {
            error.value = '请在目标卡核对范围，再选择要继续的安排。'
            return
          }
          await confirmGoal()
          if (current()) {
            if (goalSession.value?.confirmed) {
              if (draft.value === submittedDraft) draft.value = ''
            } else error.value = '请在目标卡核对范围和安排。'
          }
        } else if (clarifying.value) {
          const session = goalSession.value!
          if (session.remaining_turns === 0 || (session.daily_limit && !session.remaining_daily)) {
            error.value = '本次澄清次数已用完，可以从目标卡修改目标。'
            return
          }
          clarificationAnswer.value = text
          if (session.plan?.scope.reason === 'sequence_ambiguous' && !/^第\d+步补充/.test(text)) {
            const step = (session.plan.clauses?.findIndex(item => item.scope.status !== 'resolved') ?? -1) + 1
            if (step) clarificationAnswer.value = '第' + step + '步补充' + text
          }
          await clarify()
          if (current() && !clarificationAnswer.value && draft.value === submittedDraft) draft.value = ''
        } else {
          restoreGoalInput(text)
          await startSession()
          if (current() && draft.value === submittedDraft && !ws.error.value) draft.value = ''
        }
        return
      } else if (intent === 'next') {
        sent = await nextActivity()
        next = sent
        if (sent) localReply = { reply: currentRun.value?.status === 'active' ? '继续当前学习安排。' : '请看当前任务结果。', process: nextProcess() }
      } else if (intent === 'practice') {
        if (lastResult.value?.canRetryPractice && run.status === 'active' && !pending.value) {
          selectedReply.value = undefined
          selectedActivityId.value = ''
          sent = !!await tasks.retryPractice(lastResult.value.receipt.id)
          next = sent
          if (sent) localReply = { reply: '已安排一道补练。', process: practiceProcess() }
        } else {
          error.value = '当前没有可追加的练习，可以输入「继续」查看当前安排。'
        }
      } else if (intent === 'read') {
        if (activity?.mode !== 'learn' || view.value?.activityId !== activity.id) {
          error.value = '请先进入阅读，再回复「我读完了」。'
          return
        }
        sent = !!await tasks.acknowledgeAndEnter()
        next = sent
        if (sent) localReply = { reply: '已记录阅读完成。', process: readProcess() }
      } else if (intent === 'help' && activeQuestion.value) {
        sent = !!await tasks.help()
        if (sent && ws.hint.value) localReply = { reply: ws.hint.value, process: helpProcess() }
      } else if (target) {
        sendState.value = '学习助手正在准备回复…'
        showMessages(true)
        sent = await ask(target, text)
      } else {
        error.value = '可以用「继续」打开当前活动，或输入要查的教材主题。'
      }
      if (!current() || !sent) return
      if (localReply) addTurn(text, localReply, turnAt)
      if (submittedDraft.trim() === text && draft.value === submittedDraft) draft.value = ''
      if (next) showActivity()
      else showMessages()
    } catch (failure) {
      const detail = (failure as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
      if (current()) error.value = typeof detail === 'string' ? detail : '这次没有收到学习工具的结果，可以再试一次。'
    } finally {
      if (current()) { sendingText.value = ''; sendState.value = '' }
    }
  }

  function updateAssistant(turn: AssistantTurn) {
    artifacts.value = artifacts.value.map(artifact => artifact.type === 'assistant' && artifact.id === turn.id
      ? { ...artifact, result: turn } : artifact)
  }

  async function navigateAssistant(route: { path: string; query: Record<string, string> }) {
    if (blocked.value || validation.value || route.path !== '/student/plan') return
    assistantMode.value = false
    assistantProbeId.value = undefined
    await ws.router.push(route)
  }

  function followupAssistant(value: { sectionUid: string; probeId: string }) {
    if (blocked.value || validation.value) return
    assistantMode.value = true
    assistantSectionUid.value = value.sectionUid
    assistantProbeId.value = value.probeId
    fill('根据这次检查，建议我下一步怎么学。')
    void send()
  }
  watch(assistantSectionUid, () => { assistantProbeId.value = undefined }, { flush: 'sync' })
  watch(validation, value => { if (value) assistantMode.value = false })
  let legacyRead = 0
  watch(() => [ws.router.currentRoute.value.query.assistant_turn, auth.token], async ([id]) => {
    const request = ++legacyRead
    if (typeof id !== 'string') return
    let account: ReturnType<typeof accountSnapshot>
    try { account = accountSnapshot() } catch { return }
    try {
      const artifact = await linkWorkspaceAssistant(id)
      if (request !== legacyRead || !isCurrentAccount(account) || artifact.type !== 'assistant') return
      if (!currentRun.value) courseId.value = artifact.result.course_id
      await nextTick()
      if (request !== legacyRead || !isCurrentAccount(account)) return
      artifacts.value = [...artifacts.value.filter(item => item.id !== artifact.id), artifact].slice(-24)
      assistantSectionUid.value = artifact.result.section_uid
      assistantMode.value = true
    } catch {
      if (request === legacyRead && isCurrentAccount(account)) error.value = '未能恢复原学习助手结果，请确认使用原账号，且已完成独立验证。'
    }
  }, { immediate: true })
  onScopeDispose(() => { legacyRead++ })

  async function openCopilotProposal(proposal: CopilotProposal) {
    if (blocked.value || helpRequest.value) return
    const account = accountSnapshot()
    try {
      if (proposal.kind === 'resume') {
        const run = await learningRunsApi.read(proposal.run_id)
        if (isCurrentAccount(account)) await tasks.open(run)
      } else {
        if (currentRun.value) await ws.router.push(tasks.taskLocation())
        if (!isCurrentAccount(account)) return
        ws.resetGoal()
        restoreGoalInput(proposal.goal)
        await startSession()
      }
    } catch {
      if (isCurrentAccount(account)) error.value = '未能打开正式学习安排，请从任务卡重试。'
    }
  }

  async function continueWorkspaceFocus() {
    const focus = workspaceFocus.value
    if (!focus || blocked.value || validation.value) return
    const account = accountSnapshot()
    try {
      if (focus.run_id) {
        if (focus.run_id === currentRun.value?.id && focus.attempt_id) {
          await tasks.readResult(focus.attempt_id)
          return
        }
        await tasks.open(await learningRunsApi.read(focus.run_id))
        if (focus.attempt_id && isCurrentAccount(account)) await tasks.readResult(focus.attempt_id)
      } else if (focus.goal_session_id) await restoreSession(focus.goal_session_id)
    } catch {
      if (isCurrentAccount(account)) error.value = '未能恢复上次的学习位置。'
    }
  }

  async function openDiscussionGoal(turn: DiscussionTurn) {
    const course = currentRun.value?.course_id ?? courseId.value
    if (!course || blocked.value || validation.value) return
    const account = accountSnapshot()
    const started = generation
    sendingText.value = '核对正式学习安排'
    sendState.value = '正在读取同方法的学习安排…'
    try {
      const result = await transitionWorkspace(course, turn.id)
      if (!isCurrentAccount(account) || started !== generation) return
      if (result.kind === 'resume') {
        await tasks.open(await learningRunsApi.read(result.run_id))
      } else {
        workspaceFocus.value = { goal_session_id: result.goal_session.id, run_id: null, attempt_id: null }
        if (currentRun.value) await ws.router.push(tasks.taskLocation())
        if (isCurrentAccount(account)) await restoreSession(result.goal_session.id)
      }
    } catch (failure) {
      if (!isCurrentAccount(account) || started !== generation) return
      const detail = (failure as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
      error.value = typeof detail === 'string' ? detail : '未能打开正式学习安排，请从对话重试。'
    } finally {
      if (started === generation && isCurrentAccount(account)) { sendingText.value = ''; sendState.value = '' }
    }
  }

  async function confirmCoachingPractice(turn: CoachingTurn) {
    if (blocked.value || pending.value || !lastResult.value?.canRetryPractice
      || coachingReceipt.value !== turn.attempt_id || latestCoaching.value?.id !== turn.id) return
    const started = generation
    sendingText.value = '确认开始正式补练'
    sendState.value = '正在打开补练…'
    try {
      if (await tasks.retryPractice(turn.attempt_id) && started === generation) showActivity()
    } finally {
      if (started === generation) { sendingText.value = ''; sendState.value = '' }
    }
  }

  async function confirmHelp() {
    const request = helpRequest.value
    if (request && request.activityId === validation.value?.id) await send(request.text, true)
  }
  function cancelHelp(restoreFocus = true) {
    helpRequest.value = undefined
    if (restoreFocus) input.value?.focus({ preventScroll: true })
  }
  function selectReply(record: LearningTutoring) {
    selectedActivityId.value = record.activity_id
    selectedReply.value = record
    input.value?.focus({ preventScroll: true })
  }
  function canReply(record: LearningTutoring) {
    const run = currentRun.value
    const activity = run?.activities.find(item => item.id === record.activity_id)
    return !!run && !!activity && (!validation.value || activity.id === validation.value.id)
      && matchesTutoringMode(record, activity, tutoringMode(run, activity))
  }
  function focusTutor() {
    const activity = tutoringActivity.value
    if (!activity) return
    selectedActivityId.value = activity.id
    selectedReply.value = undefined
    const record = [...tutorsFor(activity.id)].reverse().find(item => item.status === 'completed')
    if (record && canReply(record)) selectReply(record)
    else input.value?.focus({ preventScroll: true })
  }
  async function retryReply(record: LearningTutoring) {
    if (!canReply(record) || blocked.value || tutorDisabled(record.activity_id)) return
    const started = generation
    sendingText.value = record.student_question
    sendState.value = '学习助手正在准备回复…'
    try {
      await retryTutoring(record)
      if (started === generation) showMessages()
    } finally {
      if (started === generation) { sendingText.value = ''; sendState.value = '' }
    }
  }

  // 刷新优先恢复已经进入的活动。待开始的后续题留在原回执下，由学生继续。
  const restoredActivity = ref('')
  const restoredResult = ref('')
  watch([() => currentRun.value?.id, busy, reading], async ([runId, writing, fetching]) => {
    if (!runId || writing || fetching || pending.value || view.value || lastResult.value || sendingText.value) return
    const run = currentRun.value!
    const activity = currentActivity.value
    if (run.status === 'active' && activity && (activity.status === 'in_progress'
      || (activity.position === 0 && activity.mode === 'learn'))) {
      const key = runId + ':' + activity.id
      if (restoredActivity.value === key) return
      restoredActivity.value = key
      await openActivity()
      showActivity()
      return
    }
    const previous = [...run.activities].reverse().find(item => item.attempt?.answer_saved)
    if (!previous || (activity && activity.position !== previous.position + 1)
      || restoredResult.value === previous.attempt?.id) return
    restoredResult.value = previous.attempt!.id
    await tasks.readResult(previous.attempt!.id)
  }, { flush: 'post' })
  watch([context, () => auth.token], () => { restoredActivity.value = ''; restoredResult.value = '' })

  return { compose: draft, blocked, error, input, messages, questionCard, timeline, sessionTurns,
    assistantMode, assistantSectionUid, updateAssistant, navigateAssistant, followupAssistant,
    placeholder, validation, helpRequest, selectedReply, sendState, activityExample,
    fill, send, confirmHelp, cancelHelp, canReply, selectReply, focusTutor, retryReply,
    openCopilotProposal, coachingReceipt, latestCoaching, activeCoachingPreview, historyFailed, loadHistory,
    confirmCoachingPractice, activeDiscussionPreview, latestDiscussionId, workspaceFocus, continueWorkspaceFocus, openDiscussionGoal }
}
