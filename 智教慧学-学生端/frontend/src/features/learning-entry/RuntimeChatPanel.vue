<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ScenarioPractice from './ScenarioPractice.vue'
import { History, MessageSquarePlus } from 'lucide-vue-next'
import {
  runtimeHttpError,
  runtimeRequestId,
  streamRuntimeEvents,
  type RuntimeEvent,
  teachingRuntimeApi,
  type RuntimeCommand,
  type RuntimeMaterial,
  type RuntimeConversation,
  type RuntimeReadingFocus,
  type RuntimeTurnSnapshot,
  type RuntimeTurnSummary,
  type RuntimeWaitOption,
} from '@/api/teachingRuntime'
import {
  extractRuntimeReply,
  formalCommandForAction,
  isEchoedAnswer,
  runtimeChatCommand,
  runtimeSubmitAnswer,
  type RuntimeChatKind,
  type RuntimeFormalAction,
  type RuntimeTaskContext,
  type RuntimeToolResult,
} from './runtimeChat'
import { fetchOcrResultText, getOcrTaskStatus, submitOcrTask } from '@/api/ocr'
import { useDocumentLimits } from '@/composables/useDocumentLimits'
import type { MethodDetail } from '@/api/learningMethods'
import ShortestPathDrawing from '@/features/learning-runs/ShortestPathDrawing.vue'
import MethodVisual from '@/features/learning-runs/MethodVisual.vue'
import ProcessVisual from '@/features/learning-runs/ProcessVisual.vue'
import ExampleVisual from '@/features/learning-runs/ExampleVisual.vue'
import StructureCanvasDialog from './StructureCanvasDialog.vue'
import type { VisualSpec } from '@/api/learningExamples'
import MasteryStageView from '@/features/learning-runs/MasteryStageView.vue'
import RuntimeWaitCard from './RuntimeWaitCard.vue'
import RuntimeTracePanel from './RuntimeTracePanel.vue'
import { activityFromEvent, recordActivity, summarizeRuntimeTrace, type RuntimeActivity } from './runtimeActivity'
import RuntimeMarkdown from './RuntimeMarkdown.vue'
import { accountStorageKey, accountStudentId } from '@/utils/accountSession'
import { formatUtcDateTime } from '@/utils/datetime'
import { useAuthStore } from '@/stores/auth'
import LearningHistoryPanel from './LearningHistoryPanel.vue'
import ConversationHistoryDialog from './ConversationHistoryDialog.vue'
import SrlReflectionCard from '@/features/study-plan/SrlReflectionCard.vue'
import {
  readRuntimeTaskMode,
  resolveRuntimeTaskMode,
  saveRuntimeTaskMode,
  shouldActivateTaskMode,
} from './runtimeTaskMode'

const props = defineProps<{
  courseId: number | null
  taskContext?: RuntimeTaskContext | null
  suspendTask?: () => Promise<boolean>
  canStartGoal?: boolean
  /** 页面打开时就带着任务参数：首次加载按恢复处理，不当作主动进入新任务。 */
  initialTaskRequested?: boolean
}>()
const emit = defineEmits<{
  openHistory: []
  openDiagnosis: [attemptId: string]
  taskChanged: []
  verifyBfs: []
  taskModeChange: [enabled: boolean]
}>()

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  at: string
  meta?: string
  tools?: RuntimeToolResult[]
  activity?: RuntimeActivity[]
  tokens?: number
  offerBfsVerification?: boolean
  scenarioTurn?: string
  suspendedWait?: RuntimeTurnSnapshot
}

const messages = ref<ChatMessage[]>([])
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const requestedSkill = computed(() => typeof route.query.skill_id === 'string' ? route.query.skill_id : '')
const returnSkill = computed(() => typeof route.query.return_skill_id === 'string' ? route.query.return_skill_id : '')
const requestedCourse = computed(() => Number(route.query.course_id) || null)
const diagnosticPrompt = computed(() => requestedSkill.value && (!requestedCourse.value || requestedCourse.value === props.courseId))
const creatingTarget = ref(false)

async function confirmSkillPractice() {
  const skillId = requestedSkill.value
  if (!skillId || busy.value || creatingTarget.value) return
  creatingTarget.value = true
  try {
    const previous = conversation.value
    await newConversation()
    if (!conversation.value || conversation.value === previous) return
    if (await runCommand({ kind: 'skill_practice', arguments: { skill_id: skillId } }, '开始检查点练习')) {
      const query = { ...route.query }
      delete query.skill_id
      query.conversation_id = conversation.value
      await router.replace({ query })
    }
  } finally {
    creatingTarget.value = false
  }
}

function editScenario(turnId: string, changes: Record<string, unknown>) {
  void runCommand({ kind: 'edit_example', arguments: { base_turn_id: turnId, changes } }, '修改算例并预测差异')
}

function restoreScenario(turnId: string) {
  void runCommand({ kind: 'edit_example', arguments: { base_turn_id: turnId, restore_baseline: true } }, '恢复这个算例的原条件')
}

function practiceScenario(turnId: string, form: string) {
  void runCommand({ kind: 'practice_example', arguments: { base_turn_id: turnId, form } }, '用这个算例换一种练法')
}

const conversations = ref<RuntimeConversation[]>([])
const conversation = ref('')
const historyQuery = ref('')
const archivedVisible = ref(false)
const conversationHistory = ref<InstanceType<typeof ConversationHistoryDialog>>()
const conversationsLoading = ref(false)
const conversationsError = ref('')
const listOffset = ref(0)
const moreConversations = ref(false)
const renameDraft = ref('')
const editingTitle = ref(false)
const savingConversation = ref(false)
let listRequest = 0
const historyCursor = ref<number | undefined>()
const historyBusy = ref(false)
const conversationRevision = ref<number>()
const conversationInfo = ref<RuntimeConversation | null>(null)
const conversationNotice = ref('')
const activeExecution = ref<string | null>(null)
const activeTurn = ref<string | null>(null)
const selectedConversation = computed(() => conversationInfo.value?.id === conversation.value
  ? conversationInfo.value
  : conversations.value.find(item => item.id === conversation.value))
const legacy = computed(() => {
  const student = auth.user?.id ?? accountStudentId()
  return student && props.courseId ? 'course:' + student + ':' + props.courseId : ''
})
let scopeVersion = 0
let currentStream: AbortController | null = null
let pendingRequest: { key: string; id: string } | null = null
let waitRevision: number | undefined
const draft = ref('')
const composer = ref<HTMLTextAreaElement>()
const referenceSearch = ref<HTMLDetailsElement>()
const referenceQuery = ref('')
const reflectionEntry = ref<HTMLDetailsElement>()
const readingQuote = ref<(RuntimeReadingFocus & { runId: string; label: string }) | null>(null)
const taskContextEnabled = ref(false)
const task = computed(() => taskContextEnabled.value ? props.taskContext ?? null : null)
/** 模式按对话保存；只有用户主动切换或任务切换才增加版本，异步恢复不增加。 */
let taskModeRevision = 0
let latestTurnRunId: string | null = null
let lastTaskRunId: string | null = props.taskContext?.runId ?? null
let sawTaskRun = Boolean(lastTaskRunId)

function emitTaskMode(enabled: boolean) {
  emit('taskModeChange', enabled)
}

function persistTaskMode(enabled = taskContextEnabled.value) {
  saveRuntimeTaskMode(props.courseId, conversation.value, enabled)
}

function setTaskContextEnabled(enabled: boolean, persist = true) {
  const next = enabled && Boolean(props.taskContext)
  taskContextEnabled.value = next
  taskModeRevision += 1
  if (persist) persistTaskMode(next)
  emitTaskMode(next)
}

const switchingTaskMode = ref(false)
async function toggleTaskMode() {
  if (busy.value || historyBusy.value || switchingTaskMode.value) return
  if (!taskContextEnabled.value) {
    setTaskContextEnabled(true)
    return
  }
  const scope = scopeVersion
  switchingTaskMode.value = true
  try {
    if (props.suspendTask && !await props.suspendTask()) return
    if (scope !== scopeVersion) return
    parkTaskWait()
    setTaskContextEnabled(false)
  } finally {
    switchingTaskMode.value = false
  }
}

function closeReflection() {
  if (reflectionEntry.value) reflectionEntry.value.open = false
}

/** 恢复顺序：本对话保存值 → 最近回合是否绑定当前任务 → 普通模式。 */
function restoreTaskMode(latestRunId: string | null = latestTurnRunId) {
  taskContextEnabled.value = resolveRuntimeTaskMode({
    hasTask: Boolean(props.taskContext),
    saved: readRuntimeTaskMode(props.courseId, conversation.value),
    currentRunId: props.taskContext?.runId ?? null,
    latestRunId,
  })
  emitTaskMode(taskContextEnabled.value)
}
const activeReadingQuote = computed(() => {
  const quote = readingQuote.value
  const current = task.value
  return quote && current?.runId === quote.runId
    && current.activityId === quote.activity_id && current.activityMode === 'learn'
    ? quote : null
})
watch(() => props.taskContext?.runId, runId => {
  const next = runId ?? null
  if (!next) {
    lastTaskRunId = null
    return
  }
  if (!sawTaskRun) {
    // 首次拿到任务：页面本来就有任务时按保存值恢复；否则视为用户刚进入新任务。
    sawTaskRun = true
    if (props.initialTaskRequested) restoreTaskMode()
    else setTaskContextEnabled(true)
  } else if (shouldActivateTaskMode(lastTaskRunId, next)) {
    setTaskContextEnabled(true)
  }
  lastTaskRunId = next
})
const material = ref<RuntimeMaterial | null>(null)
const materialStatus = ref('')
const materialBusy = ref(false)
const pdfSelection = ref<{ file: File; start: number | string; end: number | string } | null>(null)
const { fileError } = useDocumentLimits()
const kind = ref<RuntimeChatKind>('auto')
const capabilityState = ref<Record<string, unknown>>({})
const busy = ref(false)
const error = ref('')
const waitId = ref('')
const waitPrompt = ref('')
const waitOptions = ref<RuntimeWaitOption[]>([])
const waitAllowFreeText = ref(true)
const waitFreeTextLabel = ref('以上都不合适，自己说')
const activeWaitSnapshot = ref<RuntimeTurnSnapshot | null>(null)
const canvasDialog = ref<InstanceType<typeof StructureCanvasDialog>>()
const canvasDraftKey = ref(0)
const canvasBaseTurn = ref('')
function openCanvas(turnId = '', spec?: VisualSpec) {
  canvasBaseTurn.value = turnId
  canvasDialog.value?.open(spec)
}
const liveReply = ref<{ text: string; steps: RuntimeActivity[] } | null>(null)
const lastStrategy = ref('')
const log = ref<HTMLElement | null>(null)
function scrollViewport() { return log.value?.closest<HTMLElement>('.conversation-scroll') ?? log.value }

function quoteReading(activityId: string, focusId: string, label: string) {
  const current = task.value
  if (!current || current.activityId !== activityId || current.activityMode !== 'learn' || busy.value) return
  readingQuote.value = { runId: current.runId, activity_id: activityId, focus_id: focusId, label }
  void nextTick(() => composer.value?.focus())
}

async function findPublicReferences(topic: string, section?: string) {
  const query = topic.trim().slice(0, 120)
  if (!query || materialBusy.value) return false
  const expectedScope = scopeVersion
  const found = await runCommand({
    kind: 'find_reference',
    arguments: { query, online: 'expand', ...(section ? { section_code: section } : {}) },
  }, `在线查找「${query}」的资料`, false, null, 'tutor')
  if (!found) return false
  await nextTick()
  if (expectedScope !== scopeVersion) return false
  const viewport = scrollViewport()
  const reply = log.value?.querySelector('article:last-of-type')
  if (viewport && reply) {
    viewport.scrollTop += reply.getBoundingClientRect().top - viewport.getBoundingClientRect().top
  }
  return true
}

async function submitReferenceSearch() {
  if (await findPublicReferences(referenceQuery.value)) {
    referenceQuery.value = ''
    if (referenceSearch.value) referenceSearch.value.open = false
  }
}

function findReadingReferences(topic: string, section: string) {
  if (task.value?.activityMode === 'learn') return findPublicReferences(topic, section)
}

defineExpose({ quoteReading, findReadingReferences, enableTaskMode: () => setTaskContextEnabled(true) })
const formalEnabled = ref(false)
const formalPending = ref<RuntimeFormalAction | ''>('')
const formalActions: Array<{ action: RuntimeFormalAction; label: string; needsAttempt: boolean }> = [
  { action: 'submit', label: '提交答案', needsAttempt: true },
  { action: 'help', label: '求助', needsAttempt: true },
  { action: 'replace', label: '换验证题', needsAttempt: true },
  { action: 'retry_practice', label: '错后补练', needsAttempt: true },
  { action: 'pause', label: '暂停任务', needsAttempt: false },
  { action: 'resume', label: '继续任务', needsAttempt: false },
  { action: 'end', label: '结束任务', needsAttempt: false },
]
const submitChoice = ref('')
const submitFields = reactive<Record<string, string>>({})
const submitTreeOrder = ref('')
const submitText = ref('')
const submitAnswer = computed(() => {
  const context = task.value
  if (!context) return ''
  return runtimeSubmitAnswer(context, {
    choice: submitChoice.value,
    fields: submitFields,
    treeOrder: submitTreeOrder.value,
    text: submitText.value,
  })
})
const submitFieldLabels = computed(() => task.value?.answerFields ?? [])
const submitOptions = computed(() => task.value?.answerOptions ?? [])
const submitReady = computed(() => {
  const context = task.value
  if (!context) return false
  if (context.answerFormat === 'fields' && submitFieldLabels.value.length) {
    return submitFieldLabels.value.every(label => (submitFields[label] ?? '').trim())
  }
  if (context.answerFormat === 'tree_order') return !!submitTreeOrder.value.trim()
  if (submitOptions.value.length) return !!submitChoice.value
  return !!submitText.value.trim()
})



function clearSubmitAnswer() {
  submitChoice.value = ''
  for (const label of Object.keys(submitFields)) delete submitFields[label]
  submitTreeOrder.value = ''
  submitText.value = ''
}

function uid(): string {
  return typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function add(role: ChatMessage['role'], text: string, extra?: Partial<ChatMessage>, storedAt?: string | null) {
  messages.value.push({
    id: uid(),
    role,
    text,
    at: storedAt === undefined ? new Date().toISOString() : storedAt ?? '',
    ...extra,
  })
  void nextTick(() => {
    if (storedAt === undefined && log.value) log.value.scrollTop = log.value.scrollHeight
  })
}

function isPending(snapshot: RuntimeTurnSnapshot) {
  return snapshot.status === 'accepted' || snapshot.status === 'running'
}

function updateProgress(event: RuntimeEvent) {
  const live = liveReply.value
  if (!live) return
  if (event.type === 'turn_started') {
    live.text = ''
    live.steps = []
  } else if (event.type === 'model_started') {
    live.text = typeof event.data.completed_text === 'string' ? event.data.completed_text : ''
  } else if (event.type === 'text_preview' || event.type === 'text_delta') {
    const text = event.data.text
    if (typeof text !== 'string') return
    const viewport = log.value
    const follow = viewport && viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight < 120
    live.text = text
    if (follow) void nextTick(() => { if (viewport) viewport.scrollTop = viewport.scrollHeight })
  }
  const activity = activityFromEvent(event)
  if (activity) recordActivity(live.steps, activity)
}

async function waitForTurn(turnId: string, expectedScope: number): Promise<RuntimeTurnSnapshot> {
  const controller = new AbortController()
  currentStream?.abort()
  currentStream = controller
  activeTurn.value = turnId
  liveReply.value = { text: '', steps: [] }
  let cursor = 0
  try {
    let snapshot = await teachingRuntimeApi.snapshot(turnId)
    for (let attempt = 0; isPending(snapshot) && attempt < 3; attempt += 1) {
      if (expectedScope !== scopeVersion) throw new Error('已切换对话')
      activeExecution.value = snapshot.execution_id || null
      let streamError: unknown
      try {
        cursor = Math.max(cursor, snapshot.event_floor || 0)
        await streamRuntimeEvents(turnId, cursor, (event) => {
          if (expectedScope !== scopeVersion || currentStream !== controller || event.seq <= cursor) return
          cursor = event.seq
          updateProgress(event)
          if (event.execution_id) activeExecution.value = event.execution_id
        }, controller.signal)
      } catch (exc) {
        if (controller.signal.aborted) throw exc
        streamError = exc
      }
      snapshot = await teachingRuntimeApi.snapshot(turnId)
      if (isPending(snapshot) && streamError && attempt === 2) throw streamError
    }
    if (expectedScope !== scopeVersion) throw new Error('已切换对话')
    if (isPending(snapshot)) throw new Error('回合仍在处理，可以重新连接查看进度。')
    activeTurn.value = null
    return snapshot
  } finally {
    if (currentStream === controller) {
      currentStream = null
      liveReply.value = null
      activeExecution.value = null
    }
  }
}

function canActivateWait(snapshot: RuntimeTurnSnapshot) {
  const runId = snapshot.task_context?.run_id
  return !runId || (task.value?.runId === runId && !['paused', 'completed', 'ended'].includes(task.value.status))
}

function activateWait(snapshot: RuntimeTurnSnapshot) {
  if (snapshot.wait?.status !== 'open' || !canActivateWait(snapshot)) return
  activeWaitSnapshot.value = snapshot
  waitId.value = snapshot.wait.wait_id
  waitRevision = snapshot.revision
  waitPrompt.value = snapshot.wait.prompt || '请补充信息后继续。'
  waitOptions.value = snapshot.wait.options || []
  waitAllowFreeText.value = snapshot.wait.allow_free_text ?? true
  waitFreeTextLabel.value = snapshot.wait.free_text_label || '输入回答'
}

function pauseWait() {
  if (busy.value || !activeWaitSnapshot.value || activeWaitSnapshot.value.wait?.kind === 'approval') return
  const snapshot = activeWaitSnapshot.value
  if (!messages.value.some(item => item.suspendedWait?.wait?.wait_id === waitId.value)) {
    add('assistant', waitPrompt.value, { suspendedWait: snapshot })
  }
  waitId.value = ''
  activeWaitSnapshot.value = null
}

function parkTaskWait() {
  if (!activeWaitSnapshot.value?.task_context?.run_id) return
  if (activeWaitSnapshot.value.wait?.kind !== 'approval') {
    pauseWait()
    return
  }
  waitId.value = ''
  waitPrompt.value = ''
  waitOptions.value = []
  activeWaitSnapshot.value = null
}

function present(snapshot: RuntimeTurnSnapshot, activate = true, storedAt?: string | null) {
  activate = activate && (!snapshot.wait || canActivateWait(snapshot))
  const reply = extractRuntimeReply(snapshot)
  if (activate) {
    capabilityState.value = snapshot.capability_state || {}
    lastStrategy.value = snapshot.strategy || ''
    activateWait(snapshot)
  }
  if (isPending(snapshot)) return
  const addReply = (text: string, extras?: Partial<ChatMessage>) => add('assistant', text, extras, storedAt)
  const details = {
    scenarioTurn: snapshot.turn_id,
    tools: reply.tools, activity: summarizeRuntimeTrace(reply.trace), tokens: reply.usage?.tokens,
    offerBfsVerification: snapshot.status === 'finished' && snapshot.artifacts.some(artifact =>
      artifact.type === 'practice_feedback' && artifact.data?.coaching_verification === 'bfs'
      && artifact.data?.independent_passed === 2),
  }
  if (reply.waiting) {
    const text = snapshot.result?.response_text && reply.text !== reply.waitPrompt ? reply.text : ''
    if (text || reply.tools.length || details.activity.length || (details.tokens ?? 0) > 0) {
      addReply(text, details)
    }
    if (!activate || snapshot.wait?.status !== 'open') {
      addReply(reply.waitPrompt, {
        suspendedWait: snapshot.wait?.status === 'open' && snapshot.wait.kind !== 'approval' ? snapshot : undefined,
      })
    }
  } else if (reply.error) {
    if (reply.text || reply.tools.length) addReply(reply.text, details)
    if (activate) error.value = reply.error
    else addReply(reply.error)
  } else if (snapshot.status === 'cancelled') {
    addReply('已停止这条回复。', details)
  } else if (reply.text || reply.tools.length) {
    addReply(reply.text, details)
  } else {
    addReply('运行时已完成，但没有返回可展示文本。', details)
  }
}

async function runCommand(command: RuntimeCommand, label: string, clearDraft = false,
                          visualSpec: Record<string, unknown> | null = null,
                          forcedCapability?: string, exampleId: string | null = null,
                          attachment?: RuntimeMaterial, quote?: NonNullable<typeof readingQuote.value>): Promise<boolean> {
  if (busy.value || historyBusy.value || switchingTaskMode.value) return false
  if (!props.courseId) {
    error.value = '请先选择课程。'
    return false
  }
  if (selectedConversation.value?.archived_at) {
    error.value = '请先恢复已归档的对话。'
    return false
  }
  const expectedScope = scopeVersion
  const referenceLookup = command.kind === 'find_reference'
  const keepWait = Boolean(quote) || referenceLookup
  error.value = ''
  busy.value = true
  try {
    if (!taskContextEnabled.value && props.suspendTask && !await props.suspendTask()) return false
    if (expectedScope !== scopeVersion) return false
    if (!conversation.value || conversation.value === legacy.value) {
      await startConversation(expectedScope, referenceLookup)
      if (attachment && expectedScope === scopeVersion) material.value = { ...attachment }
      if (quote && expectedScope === scopeVersion) readingQuote.value = quote
    }
    if (expectedScope !== scopeVersion) return false
    const key = JSON.stringify([conversation.value, command, label, visualSpec, forcedCapability, exampleId, attachment, task.value?.runId, quote?.focus_id])
    if (pendingRequest?.key !== key) {
      pendingRequest = { key, id: runtimeRequestId('preview-chat') }
      add('user', quote ? label + '\n\n引用：' + quote.label : attachment ? label + '\n\n附件：' + attachment.name : label)
    }
    const accepted = await teachingRuntimeApi.accept({
      course_id: props.courseId,
      conversation_id: conversation.value,
      request_id: pendingRequest.id,
      message: label,
      material: attachment,
      capability: forcedCapability || 'auto',
      visual_spec: visualSpec,
      example_id: exampleId,
      command,
      run_id: task.value?.runId ?? null,
      section_uid: task.value?.sectionUid ?? null,
      reading_focus: quote ? { activity_id: quote.activity_id, focus_id: quote.focus_id } : undefined,
      expected_revision: conversationRevision.value,
    })
    if (expectedScope !== scopeVersion) return false
    pendingRequest = null
    conversationRevision.value = accepted.revision
    if (!keepWait) {
      waitId.value = ''
      waitPrompt.value = ''
      waitOptions.value = []
    }
    if (clearDraft) {
      draft.value = ''
      if (!quote) {
        material.value = null
        materialStatus.value = ''
      }
    }
    const snapshot = await waitForTurn(accepted.turn_id, expectedScope)
    if (expectedScope !== scopeVersion) return false
    present(snapshot, !(keepWait && waitId.value))
    void loadConversations()
    return !error.value && (!referenceLookup || snapshot.status === 'finished')
  } catch (exc) {
    await handleSubmissionError(exc, expectedScope)
    return false
  } finally {
    if (expectedScope === scopeVersion) busy.value = false
  }
}

async function send() {
  const content = draft.value.trim()
  if (!content || historyBusy.value || materialBusy.value || switchingTaskMode.value) return
  if (activeWaitSnapshot.value && !canActivateWait(activeWaitSnapshot.value)) parkTaskWait()
  if (activeReadingQuote.value) {
    await runCommand({ kind: 'auto', arguments: {} }, content, true, null, 'tutor', null, undefined, activeReadingQuote.value)
    return
  }
  if (waitId.value && waitAllowFreeText.value) {
    if (await resumeWait({ selectedOption: null, answer: content })) draft.value = ''
    return
  }
  const attachment = material.value
  if (attachment && !attachment.text.trim()) {
    materialStatus.value = '附件摘录为空，请填入文字或移除附件。'
    return
  }
  await runCommand(runtimeChatCommand(kind.value, content), content, true, null, undefined, null,
    attachment ? { ...attachment, text: attachment.text.trim() } : undefined)
}

async function chooseMaterial(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || materialBusy.value || busy.value || waitId.value) return
  const extension = file.name.split('.').pop()?.toLowerCase()
  const kind: RuntimeMaterial['kind'] | undefined = extension === 'csv' ? 'csv'
    : extension === 'txt' || extension === 'md' ? 'text'
    : extension === 'pdf' ? 'pdf_ocr'
    : extension && ['png', 'jpg', 'jpeg', 'webp'].includes(extension) ? 'image_ocr' : undefined
  if (!kind) {
    materialStatus.value = '支持文本、Markdown、CSV、PDF 和 PNG、JPEG、WebP 图片。'
    return
  }
  if (kind === 'pdf_ocr') {
    pdfSelection.value = { file, start: 1, end: 1 }
    materialStatus.value = ''
    return
  }
  pdfSelection.value = null
  await readMaterial(file, kind)
}

async function readPdfSelection() {
  const selection = pdfSelection.value
  if (!selection || materialBusy.value || busy.value || waitId.value) return
  const start = Number(selection.start)
  const end = selection.end === '' ? -1 : Number(selection.end)
  if (!Number.isSafeInteger(start) || start < 1 || !Number.isSafeInteger(end) || (end !== -1 && end < start)) {
    materialStatus.value = '请填有效的起止页，留空结束页可读到末页。'
    return
  }
  pdfSelection.value = null
  await readMaterial(selection.file, 'pdf_ocr', start, end)
}

async function readMaterial(file: File, kind: RuntimeMaterial['kind'], start = 1, end = 1) {
  const sourceScope = scopeVersion
  materialBusy.value = true
  materialStatus.value = '正在读取附件…'
  const pageLabel = end === start ? `第 ${start} 页` : `第 ${start} 页至${end < 0 ? '末页' : `第 ${end} 页`}`
  const location = kind === 'pdf_ocr' ? ' · ' + pageLabel : ''
  try {
    let extracted: string
    if (kind === 'text' || kind === 'csv') {
      if (file.size > 65536) throw new Error('附件过长，请选取需要讨论的段落或表格。')
      extracted = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()).trim()
    } else {
      const problem = fileError(file)
      if (problem) throw new Error(problem)
      materialStatus.value = kind === 'pdf_ocr' ? `正在识别 PDF ${pageLabel}…` : '正在识别题图…'
      const task = await submitOcrTask([file], {
        lang: 'ch', formula_enable: true, table_enable: true, start_page_id: start - 1,
        end_page_id: end < 0 ? -1 : end - 1,
      })
      const deadline = Date.now() + (kind === 'pdf_ocr' ? 300000 : 120000)
      while (true) {
        if (sourceScope !== scopeVersion) return
        const result = await getOcrTaskStatus(task.task_id)
        if (sourceScope !== scopeVersion) return
        if (result.status === 'failed') throw new Error(result.error || '识别失败，可以粘贴题面。')
        if (result.status === 'completed') break
        if (kind === 'pdf_ocr' && result.total_batches) {
          materialStatus.value = `正在识别 ${pageLabel}，已完成 ${result.completed_batches ?? 0}/${result.total_batches} 批。`
        }
        if (Date.now() >= deadline) throw new Error('识别超时，可以粘贴题面继续。')
        await new Promise(resolve => window.setTimeout(resolve, 2000))
      }
      extracted = await fetchOcrResultText(task.task_id)
    }
    if (sourceScope !== scopeVersion) return
    if (!extracted) throw new Error('附件里没有读到文字。')
    const name = file.name.replace(/[\r\n]/g, ' ').slice(0, 120 - location.length) + location
    material.value = { kind, name, text: extracted.slice(0, 6000) }
    materialStatus.value = extracted.length > 6000
      ? '仅载入前 6000 字，请检查范围后发送。'
      : '请核对摘录，尤其是公式、符号和表格。'
  } catch (exc) {
    if (sourceScope === scopeVersion) materialStatus.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    if (sourceScope === scopeVersion) materialBusy.value = false
  }
}

function composerEnter(event: KeyboardEvent) {
  if (event.isComposing) return
  event.preventDefault()
  void send()
}

async function runVisual(payload: {
  spec: VisualSpec
  mode: 'practice' | 'demo'
}) {
  if (canvasBaseTurn.value) {
    const turnId = canvasBaseTurn.value
    canvasBaseTurn.value = ''
    await runCommand({ kind: 'edit_example', arguments: { base_turn_id: turnId } },
      '修改画布并预测差异', false, payload.spec as unknown as Record<string, unknown>)
    return
  }
  const label = payload.mode === 'practice' ? '用画布数据出一道题' : '用画布数据演示'
  await runCommand(
    { kind: 'auto', arguments: {} }, label, false,
    payload.spec as unknown as Record<string, unknown>, payload.mode,
  )
}

function readEvidence() {
  const sectionUid = task.value?.sectionUid
  if (sectionUid) {
    void runCommand(
      { kind: 'read_learning_evidence', arguments: { section_uid: sectionUid } },
      '读取本人小节证据',
    )
  }
}

function readSource() {
  const sectionUid = task.value?.sectionUid
  if (sectionUid) {
    void runCommand(
      { kind: 'read_visible_source', arguments: { section_uid: sectionUid } },
      '读取本节可见教材',
    )
  }
}

function listRuns() {
  void runCommand({ kind: 'list_resumable_runs', arguments: {} }, '查本人可续接任务')
}

function openDiagnosis() {
  const attemptId = task.value?.attemptId
  if (attemptId) emit('openDiagnosis', attemptId)
}

function openHistory() {
  emit('openHistory')
}

async function resumeWait(payload?: { selectedOption: string | null; answer: string }) {
  const answer = (payload?.answer ?? '').trim()
  const selected = payload?.selectedOption ?? null
  if ((!answer && !selected) || !waitId.value || busy.value || historyBusy.value
    || selectedConversation.value?.archived_at) return false
  const pendingWaitId = waitId.value
  const expectedScope = scopeVersion
  const key = JSON.stringify([pendingWaitId, selected, answer])
  busy.value = true
  error.value = ''
  try {
    if (pendingRequest?.key !== key) {
      pendingRequest = { key, id: runtimeRequestId('preview-chat-resume') }
      if (!messages.value.some(item => item.suspendedWait?.wait?.wait_id === pendingWaitId)) {
        add('assistant', waitPrompt.value)
      }
      add('user', answer || waitOptions.value.find(item => item.id === selected)?.label || '继续')
    }
    const resumed = await teachingRuntimeApi.resume(pendingWaitId, {
      request_id: pendingRequest.id,
      expected_revision: waitRevision,
      ...(selected ? { selected_option: selected } : {}),
      ...(answer ? { answer } : {}),
    })
    if (expectedScope !== scopeVersion) return false
    pendingRequest = null
    conversationRevision.value = resumed.revision
    for (const item of messages.value) {
      if (item.suspendedWait?.wait?.wait_id === pendingWaitId) item.suspendedWait = undefined
    }
    activeWaitSnapshot.value = null
    waitId.value = ''
    waitPrompt.value = ''
    waitOptions.value = []
    const snapshot = await waitForTurn(resumed.turn_id, expectedScope)
    if (expectedScope !== scopeVersion) return false
    const reply = extractRuntimeReply(snapshot)
    if (!reply.waiting && !reply.error && isEchoedAnswer(reply.text, answer)) {
      error.value = '补充已提交，但运行时只回显了答案，没有返回新的说明。请重试或继续提问。'
      return false
    }
    present(snapshot)
    return !error.value
  } catch (exc) {
    await handleSubmissionError(exc, expectedScope)
    return false
  } finally {
    if (expectedScope === scopeVersion) busy.value = false
  }
}

function reset(keepComposer = false) {
  messages.value = []
  error.value = ''
  waitId.value = ''
  waitPrompt.value = ''
  waitOptions.value = []
  waitAllowFreeText.value = true
  waitFreeTextLabel.value = '以上都不合适，自己说'
  activeWaitSnapshot.value = null
  waitRevision = undefined
  activeTurn.value = null
  activeExecution.value = null
  pendingRequest = null
  if (!keepComposer) {
    referenceQuery.value = ''
    if (referenceSearch.value) referenceSearch.value.open = false
    material.value = null
    readingQuote.value = null
    pdfSelection.value = null
    materialStatus.value = ''
    materialBusy.value = false
  }
  liveReply.value = null
  formalPending.value = ''
  capabilityState.value = {}
  clearSubmitAnswer()
}

function rememberConversation() {
  const key = accountStorageKey('runtime-conversation:' + props.courseId)
  if (key) localStorage.setItem(key, conversation.value)
}

async function loadConversations(append = false) {
  if (!props.courseId || (append && conversationsLoading.value)) return
  const request = ++listRequest
  const offset = append ? listOffset.value : 0
  conversationsLoading.value = true
  conversationsError.value = ''
  if (!append) {
    conversations.value = []
    moreConversations.value = false
  }
  try {
    const rows = await teachingRuntimeApi.conversations(props.courseId, historyQuery.value, archivedVisible.value, offset)
    if (request !== listRequest) return
    const merged = new Map(conversations.value.map(item => [item.id, item]))
    rows.forEach(item => merged.set(item.id, item))
    conversations.value = [...merged.values()]
    const current = rows.find(item => item.id === conversation.value)
    if (current && current.revision >= (conversationRevision.value ?? 0)) conversationInfo.value = current
    listOffset.value = offset + rows.length
    moreConversations.value = rows.length === 30
  } catch (exc) {
    if (request === listRequest) conversationsError.value = runtimeHttpError(exc)?.message ?? '对话列表暂时无法读取。'
  } finally {
    if (request === listRequest) conversationsLoading.value = false
  }
}

function filterConversations(query: string, includeArchived: boolean) {
  historyQuery.value = query.trim()
  archivedVisible.value = includeArchived
  void loadConversations()
}

function showConversations() {
  conversationHistory.value?.open()
  void loadConversations()
}

function openStoredConversation(id: string) {
  conversationHistory.value?.close()
  if (id !== conversation.value) selectConversation(id)
}

async function startConversation(expectedScope: number, keepComposer = false) {
  if (!props.courseId) return
  const row = await teachingRuntimeApi.createConversation(props.courseId)
  if (expectedScope !== scopeVersion) return
  reset(keepComposer)
  conversation.value = row.id
  latestTurnRunId = null
  conversationInfo.value = row
  conversationNotice.value = ''
  conversationRevision.value = row.revision
  conversations.value = [row, ...conversations.value]
  rememberConversation()
  // 新行沿用当前模式；新对话按钮会在之后显式改为普通模式。
  persistTaskMode()
  void loadConversations()
}

async function newConversation() {
  const expectedScope = ++scopeVersion
  currentStream?.abort()
  busy.value = true
  try {
    await startConversation(expectedScope)
    if (expectedScope === scopeVersion) {
      canvasDraftKey.value += 1
      // 新对话默认普通模式，不继承当前正式任务的 run_id/section_uid。
      setTaskContextEnabled(false)
      readingQuote.value = null
      draft.value = ''
      historyCursor.value = undefined
    }
  } catch (exc) {
    if (expectedScope === scopeVersion) error.value = String(exc)
  } finally {
    if (expectedScope === scopeVersion) busy.value = false
  }
}

function restoreMessages(rows: RuntimeTurnSummary[], older: boolean) {
  const previous = older ? messages.value : []
  messages.value = []
  const newest = rows[0]
  for (const row of [...rows].reverse()) {
    if (row.message) add('user', row.message, undefined, row.created_at)
    if (row.snapshot) present(row.snapshot, !older && row === newest, row.updated_at ?? row.created_at)
  }
  messages.value.push(...previous)
  return newest?.snapshot
}

async function syncConversationInfo(id: string, expectedScope: number) {
  if (!id.startsWith('chat-')) return null
  const row = await teachingRuntimeApi.conversation(id)
  if (expectedScope !== scopeVersion || id !== conversation.value) return null
  conversationInfo.value = row
  conversationRevision.value = Math.max(conversationRevision.value ?? 0, row.revision)
  return row
}

async function handleSubmissionError(exc: unknown, expectedScope: number) {
  if (expectedScope !== scopeVersion) return
  const problem = runtimeHttpError(exc)
  error.value = problem?.message ?? String(exc)
  if (problem?.code !== 'CONFLICT_STALE_REVISION' || !pendingRequest) return
  try {
    const row = await syncConversationInfo(conversation.value, expectedScope)
    if (row?.archived_at && expectedScope === scopeVersion) error.value = ''
  } catch {
    // 保留服务器原来的失败原因及输入草稿。
  }
}

function openEmptyComposer(message: string) {
  selectConversation('')
  conversationNotice.value = message
  void loadConversations()
}

async function loadHistory(older = false, restoreLast = false) {
  if (!props.courseId || !conversation.value) return
  const expectedScope = scopeVersion
  const id = conversation.value
  const courseId = props.courseId
  historyBusy.value = true
  const modeAtStart = taskModeRevision
  try {
    if (!older) {
      const info = await syncConversationInfo(id, expectedScope)
      if (expectedScope !== scopeVersion) return
      if (restoreLast && info?.archived_at) {
        openEmptyComposer('上次的对话已归档。可以直接发送新消息，或在对话列表中查看归档记录。')
        return
      }
    }
    const rows = await teachingRuntimeApi.list(courseId, 20, id, older ? historyCursor.value : undefined)
    if (expectedScope !== scopeVersion) return
    const anchor = older ? log.value?.querySelector('.runtime-chat-message') : null
    const oldTop = anchor?.getBoundingClientRect().top
    if (!older) {
      latestTurnRunId = rows[0]?.snapshot?.task_context?.run_id ?? null
      if (modeAtStart === taskModeRevision) restoreTaskMode(latestTurnRunId)
    }
    const latest = restoreMessages(rows, older)
    historyCursor.value = rows.length === 20 ? rows[rows.length - 1].revision : undefined
    if (anchor && oldTop !== undefined) {
      await nextTick()
      const viewport = scrollViewport()
      if (expectedScope === scopeVersion && anchor.isConnected && viewport) {
        viewport.scrollTop += anchor.getBoundingClientRect().top - oldTop
      }
    }
    if (!older) {
      const context = latest?.task_context
      if (context?.run_id && context.reading_focus) {
        const { activity_id, focus_id, label } = context.reading_focus
        readingQuote.value = { runId: context.run_id, activity_id, focus_id, label }
      }
      conversationRevision.value = Math.max(conversationRevision.value ?? 0, rows[0]?.revision ?? 0)
      if (latest && isPending(latest) && canActivateWait(latest) && !selectedConversation.value?.archived_at) {
        busy.value = true
        const settled = await waitForTurn(latest.turn_id, expectedScope)
        if (expectedScope === scopeVersion) present(settled)
      }
    }
  } catch (exc) {
    if (expectedScope !== scopeVersion) return
    const problem = runtimeHttpError(exc)
    if (restoreLast && problem?.status === 404) {
      openEmptyComposer('上次的对话已找不到，可以直接发送新消息。')
    } else {
      error.value = problem?.message ?? String(exc)
    }
  } finally {
    if (expectedScope === scopeVersion) {
      historyBusy.value = false
      if (!older) busy.value = false
    }
  }
}

function selectConversation(id: string, restoreLast = false) {
  scopeVersion += 1
  if (id !== conversation.value) canvasDraftKey.value += 1
  currentStream?.abort()
  reset()
  busy.value = false
  historyBusy.value = false
  editingTitle.value = false
  savingConversation.value = false
  draft.value = ''
  historyCursor.value = undefined
  conversationRevision.value = undefined
  conversationInfo.value = null
  conversationNotice.value = ''
  conversation.value = id
  latestTurnRunId = null
  restoreTaskMode(null)
  rememberConversation()
  void loadHistory(false, restoreLast)
}

async function updateConversation(change: { title?: string; archived?: boolean }) {
  if (!selectedConversation.value || savingConversation.value) return
  const expectedScope = scopeVersion
  savingConversation.value = true
  conversationsError.value = ''
  try {
    const row = await teachingRuntimeApi.updateConversation(conversation.value, change)
    if (expectedScope !== scopeVersion) return
    conversationInfo.value = row
    conversations.value = conversations.value.map(item => item.id === row.id ? row : item)
    error.value = ''
    editingTitle.value = false
    void loadConversations()
  } catch (exc) {
    if (expectedScope === scopeVersion) {
      const message = runtimeHttpError(exc)?.message ?? '对话操作未保存，请重试。'
      if (conversationHistory.value?.isOpen()) conversationsError.value = message
      else error.value = message
    }
  } finally {
    if (expectedScope === scopeVersion) savingConversation.value = false
  }
}

async function archiveConversation(id: string, archived: boolean) {
  if (savingConversation.value) return
  const expectedScope = scopeVersion
  savingConversation.value = true
  conversationsError.value = ''
  try {
    const row = await teachingRuntimeApi.updateConversation(id, { archived })
    if (expectedScope !== scopeVersion) return
    conversations.value = conversations.value.map(item => item.id === row.id ? row : item)
    if (id === conversation.value) {
      conversationInfo.value = row
      conversationNotice.value = archived
        ? '当前对话已归档；可在对话历史中恢复或查看。'
        : ''
    }
    void loadConversations()
  } catch (exc) {
    if (expectedScope === scopeVersion) {
      const message = runtimeHttpError(exc)?.message ?? '对话归档操作未保存，请重试。'
      if (conversationHistory.value?.isOpen()) conversationsError.value = message
      else error.value = message
    }
  } finally {
    if (expectedScope === scopeVersion) savingConversation.value = false
  }
}

function reloadConversation() {
  reset()
  void loadHistory()
}

async function cancelActive() {
  if (!activeExecution.value) return
  try {
    await teachingRuntimeApi.cancel(activeExecution.value, { request_id: runtimeRequestId('chat-cancel') })
  } catch (exc) {
    error.value = String(exc)
  }
}

function initializeConversation() {
  listRequest += 1
  conversationHistory.value?.close()
  const key = accountStorageKey('runtime-conversation:' + props.courseId)
  lastTaskRunId = props.taskContext?.runId ?? null
  sawTaskRun = Boolean(lastTaskRunId)
  conversations.value = []
  conversationsError.value = ''
  conversationsLoading.value = false
  listOffset.value = 0
  moreConversations.value = false
  historyQuery.value = ''
  archivedVisible.value = false
  const origin = route.query.conversation_id
  const fromEvidence = typeof origin === 'string' && origin.startsWith('chat-')
    && (!requestedCourse.value || requestedCourse.value === props.courseId)
  selectConversation(fromEvidence ? origin : key ? localStorage.getItem(key) || '' : '', true)
  void loadConversations()
}

function onStorage(event: StorageEvent) {
  if (event.key === 'token') {
    listRequest += 1
    conversationHistory.value?.close()
    conversations.value = []
    conversationsError.value = ''
    conversationsLoading.value = false
    moreConversations.value = false
    selectConversation('')
  }
}

async function loadFormalRollout() {
  if (!props.courseId) {
    formalEnabled.value = false
    return
  }
  try {
    const rollout = await teachingRuntimeApi.rollout(props.courseId)
    formalEnabled.value = rollout.formal_command_version === 'p5' && !rollout.drain_enabled
  } catch {
    formalEnabled.value = false
  }
}

function formalLabel(action: RuntimeFormalAction): string {
  return formalActions.find(item => item.action === action)?.label || action
}

function formalAttemptAvailable(action: RuntimeFormalAction): boolean {
  const context = task.value
  if (!context) return false
  return action === 'retry_practice'
    ? !!(context.attemptId || context.lastAttemptId)
    : !!context.attemptId
}

function requestFormal(action: RuntimeFormalAction) {
  if (!formalEnabled.value || busy.value) return
  formalPending.value = action
}

async function executeFormal() {
  const action = formalPending.value
  const context = task.value
  if (!action || !context || busy.value) return
  const command = formalCommandForAction(action, context, action === 'submit' ? submitAnswer.value : null)
  formalPending.value = ''
  if (!command) {
    error.value = action === 'submit'
      ? '请先按当前题型填写完整答案，再提交。'
      : '当前活动没有可用的作答尝试，无法执行该操作。'
    return
  }
  const ok = await runCommand(command, `正式操作：${formalLabel(action)}`)
  if (ok) {
    if (action === 'submit') clearSubmitAnswer()
    emit('taskChanged')
  }
}

onMounted(() => {
  initializeConversation()
  window.addEventListener('storage', onStorage)
  void loadFormalRollout()
})
onBeforeUnmount(() => {
  scopeVersion += 1
  listRequest += 1
  currentStream?.abort()
  window.removeEventListener('storage', onStorage)
})
watch([() => props.courseId, () => auth.sessionVersion], () => {
  initializeConversation()
  formalEnabled.value = false
  void loadFormalRollout()
})
watch(() => props.taskContext?.attemptId, () => {
  formalPending.value = ''
  clearSubmitAnswer()
})
</script>

<template>
  <section class="runtime-chat" aria-label="学习助手">
    <header class="runtime-chat-head">
      <div class="runtime-chat-head-main">
        <span class="runtime-chat-eyebrow">学习助手</span>
        <span v-if="conversation" class="runtime-current-title" :title="selectedConversation?.title">
          {{ selectedConversation?.title || (conversation === legacy ? '旧版对话' : '学习对话') }}
        </span>
      </div>
      <div class="runtime-chat-actions">
        <span v-if="busy && !liveReply && !historyBusy" class="runtime-chat-status" role="status">正在提交</span>
        <span v-if="props.taskContext && !taskContextEnabled" class="runtime-chat-status runtime-task-mode-hint">有进行中任务，可切回任务模式</span>
        <button
          v-if="props.taskContext"
          type="button"
          class="runtime-chat-icon"
          :aria-pressed="taskContextEnabled"
          :disabled="busy || historyBusy || switchingTaskMode"
          :title="taskContextEnabled ? '切到普通对话，暂停任务并保留已保存的进度' : '切回任务模式，查看当前任务'"
          @click="toggleTaskMode"
        >{{ taskContextEnabled ? '任务模式' : '普通模式' }}</button>
        <button v-if="activeExecution" type="button" class="runtime-chat-icon" @click="cancelActive">停止</button>
      </div>
    </header>
    <div v-if="returnSkill && courseId" class="runtime-chat-actions">
      <RouterLink class="aly-btn-ghost" :to="{ path: '/student/plan',
        query: { skill_id: returnSkill, course_id: courseId } }">返回对应检查点</RouterLink>
    </div>
    <div v-if="diagnosticPrompt" class="runtime-chat-actions">
      <button type="button" class="aly-btn-ghost" :disabled="busy || creatingTarget || historyBusy"
        @click="confirmSkillPractice">开始检查点练习</button>
    </div>
    <ConversationHistoryDialog v-if="courseId" ref="conversationHistory"
      :rows="conversations" :current-id="conversation" :legacy-id="legacy"
      :query="historyQuery" :include-archived="archivedVisible" :loading="conversationsLoading"
      :error="conversationsError" :has-more="moreConversations" :has-actions="!!selectedConversation"
      @filter="filterConversations" @select="openStoredConversation" @more="loadConversations(true)"
      @archive="archiveConversation">
      <div v-if="selectedConversation" class="runtime-conversations-actions">
        <form v-if="editingTitle" @submit.prevent="updateConversation({ title: renameDraft.trim() })">
          <input v-model="renameDraft" class="ws-search" maxlength="120" aria-label="对话名称">
          <button type="submit" class="ws-btn" :disabled="!renameDraft.trim() || savingConversation">保存</button>
          <button type="button" class="ws-btn" @click="editingTitle = false">取消</button>
        </form>
        <template v-else>
          <button type="button" class="ws-btn" :disabled="savingConversation"
            @click="renameDraft = selectedConversation.title; editingTitle = true">重命名当前对话</button>
          <button type="button" class="ws-btn" :disabled="savingConversation"
            @click="updateConversation({ archived: !selectedConversation.archived_at })">
            {{ selectedConversation.archived_at ? '恢复当前对话' : '归档当前对话' }}
          </button>
        </template>
      </div>
    </ConversationHistoryDialog>

    <div ref="log" class="runtime-chat-log" :class="{ 'quiet-log': task && !messages.length && !historyBusy }" role="log" aria-live="polite">
      <button v-if="historyCursor" class="runtime-chat-icon" type="button" :disabled="historyBusy" @click="loadHistory(true)">
        {{ historyBusy ? '正在加载更早的消息…' : '加载更早的消息' }}
      </button>
      <p v-if="historyBusy && !messages.length" class="runtime-chat-empty" role="status">正在恢复对话…</p>
      <div v-else-if="!task && !messages.length" class="runtime-chat-empty">
        <strong>从一个问题或学习目标开始</strong>
        <p>可以提问，也可以指定一个小节开始带练。</p>
      </div>
      <article v-for="item in messages" :key="item.id" class="runtime-chat-message" :class="item.role">
        <div class="runtime-chat-bubble">
          <time v-if="item.role === 'user' && item.at" class="runtime-message-time" :datetime="item.at">{{ formatUtcDateTime(item.at) }}</time>
          <RuntimeMarkdown v-if="item.role === 'assistant' && item.text" :text="item.text" />
          <p v-else-if="item.role === 'user'">{{ item.text }}</p>
          <small v-if="item.meta">{{ item.meta }}</small>
          <button v-if="item.offerBfsVerification && canStartGoal" type="button" class="runtime-chat-icon"
            @click="emit('verifyBfs')">去做正式验证</button>
          <button v-if="item.suspendedWait && canActivateWait(item.suspendedWait) && item.suspendedWait.wait?.wait_id !== waitId"
            type="button" class="runtime-chat-icon" :disabled="busy || !!waitId || !!selectedConversation?.archived_at"
            @click="activateWait(item.suspendedWait)">回到这题</button>
          <div v-for="tool in item.tools" :key="tool.id" class="runtime-chat-tool" :class="{ 'visual-result': tool.raw || tool.process }">
            <template v-if="!tool.raw && !tool.process">
              <span class="runtime-chat-tool-kind">{{ tool.label }}</span>
              <span v-if="tool.title || tool.sectionName">{{ tool.title || tool.sectionName }}</span>
              <span v-if="tool.runCount != null">{{ tool.runCount }} 条可续接</span>
            </template>
            <ul v-if="tool.links?.length" class="runtime-chat-sources">
              <li v-for="source in tool.links" :key="source.url">
                <strong v-if="tool.type === 'find_reference'">{{ source.title }}</strong>
                <a v-else :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }}</a>
                <span v-if="source.publisher"> · {{ source.publisher }}</span>
                <span v-if="source.reviewStatus === 'discovered'"> · 在线发现，待核</span>
                <span v-else-if="source.reviewStatus === 'catalogued'"> · 原站链接</span>
                <div v-if="source.guide">{{ source.guide }}</div>
                <a v-if="tool.type === 'find_reference'" :href="source.url" target="_blank" rel="noopener noreferrer"
                  :aria-label="`打开原文：${source.title}`">打开原文</a>
                <div v-if="source.license">
                  {{ source.license }}
                  <a v-if="source.licenseUrl" :href="source.licenseUrl" target="_blank" rel="noopener noreferrer">许可说明</a>
                </div>
                <a v-if="source.alternateUrl" :href="source.alternateUrl" target="_blank" rel="noopener noreferrer">备用入口</a>
              </li>
            </ul>
            <div v-if="tool.review?.length" class="runtime-chat-review">
              <p>待人工复核</p>
              <ol>
                <li v-for="entry in tool.review" :key="entry.id">
                  <strong>{{ entry.label }}</strong>
                  <div v-if="entry.expectation">{{ entry.expectation }}</div>
                  <blockquote v-if="entry.quote">{{ entry.quote }}</blockquote>
                  <div>{{ entry.suggestion }}</div>
                </li>
              </ol>
            </div>
            <ul v-if="tool.quotes?.length" class="runtime-chat-sources">
              <li v-for="entry in tool.quotes" :key="entry.quote">
                <q>{{ entry.quote }}</q>
                <span v-if="entry.found && entry.lineStart !== null">
                  · 摘录第 {{ entry.lineStart }}<template v-if="entry.lineEnd !== entry.lineStart">–{{ entry.lineEnd }}</template> 行
                </span>
                <span v-else> · 摘录中未找到</span>
              </li>
            </ul>
            <div v-if="tool.type === 'simulate_example' && tool.raw" class="runtime-chat-drawing">
              <ShortestPathDrawing v-if="tool.graph && tool.trace?.length" :graph="tool.graph" :trace="tool.trace" compact />
              <ExampleVisual v-else :algorithm="tool.algorithm || 'example'" :data="tool.raw" compact />
            </div>
            <ScenarioPractice v-if="tool.raw && item.scenarioTurn && (tool.type === 'example_comparison' || tool.raw.parameters)"
              :result="tool.raw" :disabled="busy || historyBusy || !!waitId || taskContextEnabled"
              @edit="editScenario(item.scenarioTurn, $event)" @practice="practiceScenario(item.scenarioTurn, $event)"
              @canvas="openCanvas(item.scenarioTurn, $event)" @restore="restoreScenario(item.scenarioTurn)" />
            <div v-if="tool.type === 'demonstrate_method' && tool.raw" class="runtime-chat-method">
              <MethodVisual :detail="tool.raw as unknown as MethodDetail" compact />
            </div>
            <ProcessVisual v-if="tool.process" :process="tool.process" />
          </div>
          <RuntimeTracePanel v-if="item.activity?.length || (item.tokens ?? 0) > 0"
            :steps="item.activity ?? []" :tokens="item.tokens" />
        </div>
      </article>
      <article v-if="liveReply" class="runtime-chat-message assistant runtime-chat-live">
        <div class="runtime-chat-bubble">
          <RuntimeTracePanel :steps="liveReply.steps" active />
          <div v-if="liveReply.text" class="runtime-chat-live-text" aria-live="off">{{ liveReply.text }}</div>
        </div>
      </article>
    </div>

    <p v-if="selectedConversation?.archived_at" class="runtime-chat-status" role="status">
      这段对话已归档。恢复后可以继续发送。
      <button type="button" class="runtime-chat-icon" @click="updateConversation({ archived: false })">恢复对话</button>
    </p>
    <p v-else-if="conversationNotice" class="runtime-chat-status" role="status">{{ conversationNotice }}</p>

    <p v-if="error" class="runtime-chat-error" role="alert">
      {{ error }}
      <button v-if="conversation && !busy" class="runtime-chat-icon" type="button" @click="reloadConversation">
        {{ activeTurn ? '重新连接' : '刷新对话' }}
      </button>
    </p>
    <RuntimeWaitCard
      v-if="waitId"
      :prompt="waitPrompt"
      :options="waitOptions"
      :allow-free-text="waitAllowFreeText"
      :free-text-label="waitFreeTextLabel"
      use-composer
      :disabled="busy || !!selectedConversation?.archived_at"
      @resume="resumeWait"
    />
    <button v-if="waitId && activeWaitSnapshot?.wait?.kind !== 'approval'" :disabled="busy"
      type="button" class="runtime-chat-icon runtime-pause-wait" @click="pauseWait">先放一放</button>

    <slot />

    <div class="runtime-chat-dock">
      <div v-if="courseId" class="runtime-chat-dock-actions" role="group" aria-label="会话操作">
        <button type="button" class="ws-btn small" @click="newConversation">
          <MessageSquarePlus :size="14" aria-hidden="true" />新对话
        </button>
        <button type="button" class="ws-btn small" aria-haspopup="dialog" @click="showConversations">
          <History :size="14" aria-hidden="true" />对话历史
        </button>
      </div>
      <form class="runtime-chat-composer" @submit.prevent="send">
        <div v-if="pdfSelection" class="runtime-pdf-range">
          <span>{{ pdfSelection.file.name }}</span>
          <label>起始页 <input v-model.number="pdfSelection.start" type="number" min="1"></label>
          <label>结束页 <input v-model.number="pdfSelection.end" type="number" min="1" placeholder="末页"></label>
          <button type="button" @click="readPdfSelection">识别</button>
          <button type="button" @click="pdfSelection = null">取消</button>
        </div>
        <div v-if="activeReadingQuote" class="runtime-reading-quote">
          <span>引用：{{ activeReadingQuote.label }}</span>
          <button type="button" class="runtime-chat-icon" @click="readingQuote = null">取消引用</button>
        </div>
        <div v-else-if="material" class="runtime-material">
          <label for="runtime-material-excerpt">{{ material.name }}</label>
          <button type="button" class="runtime-chat-icon" @click="material = null; materialStatus = ''">移除</button>
          <textarea id="runtime-material-excerpt" v-model="material.text" :disabled="busy" maxlength="6000" rows="4" />
        </div>
        <p v-if="materialStatus" class="runtime-material-status" role="status">{{ materialStatus }}</p>
        <div class="runtime-chat-row">
          <label class="runtime-chat-attachment" title="添加题图或材料" aria-label="添加题图或材料">
            <span aria-hidden="true">{{ materialBusy ? '…' : '＋' }}</span>
            <input type="file" accept=".txt,.md,.csv,.pdf,.png,.jpeg,.jpg,.webp"
              :disabled="busy || materialBusy || historyBusy || !!waitId || !!activeReadingQuote || !courseId || !!selectedConversation?.archived_at"
              aria-label="添加题图或材料" @change="chooseMaterial">
          </label>
          <textarea ref="composer" v-model="draft" :disabled="busy || historyBusy || !courseId || !!selectedConversation?.archived_at" maxlength="4000"
            :placeholder="activeReadingQuote ? '问这段内容，例如“为什么是这一步？”' : waitId && waitAllowFreeText ? '回答、补充条件或请我给提示' : task ? '问学习助手：例如“这一步为什么这样做？”' : '提问或带练，例如“KMP 带练”'"
            aria-label="学习助手输入" rows="1" @keydown.enter.exact="composerEnter" />
          <button type="submit" :disabled="busy || materialBusy || historyBusy || !draft.trim() || !courseId || !!selectedConversation?.archived_at">发送</button>
        </div>
      </form>

      <div v-if="courseId" class="runtime-chat-tools">
        <details ref="referenceSearch" class="runtime-tool">
          <summary>在线找资料</summary>
          <form class="runtime-tool-body runtime-reference-search" @submit.prevent="submitReferenceSearch">
            <input v-model="referenceQuery" type="search" maxlength="120" placeholder="例如：快排双指针交换法"
              aria-label="要查的算法或知识点"
              :disabled="busy || materialBusy || historyBusy || !!selectedConversation?.archived_at">
            <button type="submit" :disabled="!referenceQuery.trim() || busy || materialBusy || historyBusy || switchingTaskMode || !!selectedConversation?.archived_at">
              搜索
            </button>
          </form>
        </details>
        <details v-if="task" class="runtime-tool runtime-task">
          <summary>学习进度</summary>
          <div class="runtime-tool-body">
            <p class="runtime-task-goal">
              <strong>{{ task.goal }}</strong>
              <span>{{ task.status }} · {{ task.activityTitle || '无当前活动' }}</span>
            </p>
            <div class="runtime-task-actions">
              <button type="button" :disabled="busy || !task.sectionUid" @click="readEvidence">读本人证据</button>
              <button type="button" :disabled="busy || !task.sectionUid" @click="readSource">读可见教材</button>
              <button type="button" :disabled="busy" @click="listRuns">查可续接任务</button>
              <button type="button" :disabled="!task.attemptId" @click="openDiagnosis">打开诊断</button>
              <button type="button" @click="openHistory">打开任务历史</button>
            </div>
            <MasteryStageView :capability="String(capabilityState.capability || 'tutor')"
              :strategy="lastStrategy" />
            <details>
              <summary>学习历史</summary>
              <LearningHistoryPanel :course-id="courseId" />
            </details>
          </div>
        </details>

        <button class="runtime-tool-trigger" type="button" aria-haspopup="dialog" @click="openCanvas()">添加图或表</button>
        <StructureCanvasDialog :key="`${courseId}:${auth.sessionVersion}:${canvasDraftKey}`" ref="canvasDialog" :disabled="busy"
          @submit="runVisual" />

        <details v-if="courseId" ref="reflectionEntry" class="runtime-tool runtime-reflection">
          <summary>学习反思（可跳过）</summary>
          <div class="runtime-tool-body">
            <div class="runtime-reflection-head">
              <span>写一句有助于调整下一步；暂时不写也不影响对话。</span>
              <button type="button" class="runtime-chat-icon" @click="closeReflection">稍后再说（跳过）</button>
            </div>
            <SrlReflectionCard :course-id="courseId" :run-id="props.taskContext?.runId ?? null" />
          </div>
        </details>

        <details v-if="task && formalEnabled" class="runtime-tool runtime-formal">
          <summary>更多任务操作</summary>
          <div class="runtime-tool-body">
            <template>
              <div class="runtime-task-actions">
                <button
                  v-for="item in formalActions"
                  :key="item.action"
                  type="button"
                  :disabled="busy || (item.needsAttempt && !formalAttemptAvailable(item.action))"
                  @click="requestFormal(item.action)"
                >{{ item.label }}</button>
              </div>
              <div v-if="formalPending === 'submit'" class="runtime-submit">
                <p v-if="task.questionDescription">{{ task.questionDescription }}</p>
                <template v-if="task.answerFormat === 'fields' && submitFieldLabels.length">
                  <label v-for="label in submitFieldLabels" :key="label">
                    <span>{{ task.fieldInput === 'integer' ? label : label + ' 的编码' }}</span>
                    <input v-model="submitFields[label]" type="text" :inputmode="task.fieldInput === 'integer' ? 'numeric' : 'text'"
                      :maxlength="task.fieldInput === 'integer' ? 2 : 16" autocomplete="off" :disabled="busy">
                  </label>
                </template>
                <label v-else-if="task.answerFormat === 'tree_order'">
                  <span>访问顺序（用英文逗号分隔）</span>
                  <input v-model="submitTreeOrder" type="text" autocomplete="off" :disabled="busy"
                    placeholder="例如 A,B,C">
                </label>
                <template v-else-if="submitOptions.length">
                  <label v-for="option in submitOptions" :key="option.key" class="runtime-submit-option">
                    <input v-model="submitChoice" type="radio" name="runtime-submit-answer" :value="option.key" :disabled="busy">
                    <span>{{ option.key }}. {{ option.text }}</span>
                  </label>
                </template>
                <label v-else>
                  <span>答案</span>
                  <input v-model="submitText" type="text" autocomplete="off" :disabled="busy">
                </label>
              </div>
              <div v-if="formalPending" class="runtime-formal-confirm" role="alert">
                <span v-if="formalPending === 'submit'">确认提交答案？会走原判分和回执账本。</span>
                <span v-else>确认执行“{{ formalLabel(formalPending) }}”？会走原任务/作答账本。</span>
                <button type="button" :disabled="busy || (formalPending === 'submit' && !submitReady)" @click="executeFormal">确认</button>
                <button type="button" :disabled="busy" @click="formalPending = ''">取消</button>
              </div>
            </template>
            <small>正式命令由 P5 效果账本幂等；失败/未知状态会显式提示，不自动重放。</small>
          </div>
        </details>
      </div>
    </div>
  </section>
</template>

<style scoped>
.runtime-chat {
  border: 0;
  border-radius: 0;
  background: transparent;
  padding: 0;
  margin-bottom: 10px;
  display: flex;
  flex: 1 0 auto;
  min-height: 360px;
  flex-direction: column;
}
.runtime-chat-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.runtime-chat-head-main { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.runtime-current-title { max-width: min(40ch, 75vw); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-primary); font-size: 13px; }
.runtime-conversations-actions, .runtime-conversations-actions form { display: flex; flex-wrap: wrap; gap: 6px; width: 100%; }
.runtime-conversations-actions input { min-width: min(165px, 100%); flex: 1; }
.runtime-message-time { display: block; margin-bottom: 4px; color: var(--text-secondary); font-size: 11px; }
.runtime-chat-eyebrow { margin: 0; font-size: 12px; color: var(--text-secondary); }
.runtime-chat h2 { margin: 0; font-size: 16px; }
.runtime-chat-sub { margin: 4px 0 0; color: var(--text-secondary); font-size: 12px; }
.runtime-chat-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.runtime-chat-status { font-size: 12px; color: var(--text-secondary); }
.runtime-task-mode-hint { overflow-wrap: anywhere; }
.runtime-chat-link, .runtime-chat-icon { font-size: 12px; color: var(--color-primary); background: transparent; border: 0; cursor: pointer; text-decoration: underline; }
.runtime-task-actions { display: flex; gap: 6px; flex-wrap: wrap; margin: 8px 0; }
.runtime-task-actions button { padding: 5px 9px; border-radius: 7px; border: 1px solid var(--bg-divider); background: transparent; color: inherit; font-size: 12px; }
.runtime-task-actions button:disabled { opacity: .45; }
.runtime-task-goal { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; margin: 0; font-size: 12px; }
.runtime-task-goal strong { font-size: 13px; font-weight: 600; }
.runtime-task-goal span { color: var(--text-secondary); }
.runtime-task small { color: var(--text-secondary); font-size: 11px; }
.runtime-chat-tools { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 8px; padding: 2px 0 0; }
.runtime-tool { border: 1px solid var(--bg-divider); border-radius: 999px; background: transparent; padding: 0; }
.runtime-tool-trigger {
  padding: 5px 11px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 12px;
  line-height: 1.4;
  cursor: pointer;
}
.runtime-tool > summary {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 11px;
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.4;
  list-style: none;
  cursor: pointer;
}
.runtime-tool > summary::-webkit-details-marker { display: none; }
.runtime-tool > summary::before { content: '▸'; color: var(--text-secondary); font-size: 10px; transition: transform .16s ease; }
.runtime-tool[open] > summary::before { transform: rotate(90deg); }
.runtime-tool[open] {
  flex: 1 1 100%;
  border-radius: 12px;
  background: var(--bg-secondary);
}
.runtime-tool[open] > summary { color: inherit; padding-bottom: 2px; }
.runtime-tool-body { max-height: min(46vh, 390px); overflow: auto; padding: 2px 12px 10px; }
.runtime-reference-search { display: flex; gap: 8px; }
.runtime-reference-search input { flex: 1; min-width: 0; padding: 6px 8px; border: 1px solid var(--bg-divider); border-radius: 8px; background: var(--bg-content); color: inherit; font: inherit; }
.runtime-reference-search button { flex: none; padding: 6px 10px; border: 1px solid var(--bg-divider); border-radius: 8px; background: transparent; color: var(--color-primary); font: inherit; }
.runtime-reference-search button:disabled { opacity: .5; }
.runtime-reflection { min-width: 0; max-width: 100%; }
.runtime-reflection .runtime-tool-body { overflow-x: hidden; }
.runtime-reflection-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; flex-wrap: wrap; margin: 2px 0 8px; color: var(--text-secondary); font-size: 11.5px; line-height: 1.6; }
.runtime-reflection-head span { min-width: 0; overflow-wrap: anywhere; }
.runtime-formal[open] { border-color: var(--orange); background: var(--bg-secondary); }
.runtime-formal > summary { color: var(--orange); }
.runtime-submit { display: grid; gap: 8px; margin: 8px 0; padding: 8px; border-radius: 8px; background: var(--bg-secondary); font-size: 12px; }
.runtime-submit p { margin: 0; color: var(--text-secondary); }
.runtime-submit label { display: grid; gap: 4px; }
.runtime-submit label span { overflow-wrap: anywhere; }
.runtime-submit input[type="text"] { padding: 7px 9px; border-radius: 7px; border: 1px solid var(--bg-divider); background: var(--bg-content); color: inherit; }
.runtime-submit-option { display: flex !important; align-items: flex-start; gap: 6px; }
.runtime-formal-confirm { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin: 8px 0; color: var(--orange); font-size: 12px; }
.runtime-formal-confirm button { padding: 5px 10px; border-radius: 7px; border: 1px solid var(--bg-divider); background: transparent; color: inherit; }
.runtime-formal small { display: block; color: var(--text-secondary); font-size: 11px; margin-top: 4px; }
.runtime-chat-live-text { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.75; margin-block-start: 10px; }
.runtime-chat-log { display: flex; flex: 1; flex-direction: column; gap: 20px; min-height: 220px; padding: 12px 0; margin: 0; }
.runtime-chat-empty { margin: auto; padding: 32px 14px 24px; text-align: center; color: var(--text-secondary); font-size: 15px; }
.runtime-chat-empty strong { display: block; margin-bottom: 6px; color: var(--text-primary); font-size: clamp(20px, 2.6vw, 32px); font-weight: 730; }
.runtime-chat-log.quiet-log { flex: none; min-height: 0; padding: 0; }
.runtime-chat-message { display: flex; gap: 10px; align-items: flex-start; padding: 0; background: transparent; }
.runtime-chat-message.user { flex-direction: row-reverse; }
.runtime-chat-bubble { min-width: 0; max-width: min(100%, 70ch); color: var(--text-primary); }
.runtime-chat-message.user .runtime-chat-bubble {
  max-width: min(82%, 64ch); border-radius: 14px; padding: 8px 13px;
  background: var(--accent-soft, var(--bg-container));
}
.runtime-chat-bubble > p { margin: 0; font-size: 15px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.runtime-chat-bubble small { display: block; margin-top: 4px; color: var(--text-secondary, #a6adc8); font-size: 11px; }
.runtime-chat-tool { display: flex; flex-wrap: wrap; gap: 4px 10px; margin-top: 8px; padding: 6px 9px; border: 1px solid var(--bg-divider, #313244); border-radius: 8px; background: var(--bg-secondary); color: var(--text-secondary, #a6adc8); font-size: 11.5px; line-height: 1.5; }
.runtime-chat-tool-kind { color: var(--color-primary, #f5c2e7); font-weight: 600; }
.runtime-chat-tool.visual-result { display: block; border: 0; padding: 0; background: transparent; }
.runtime-chat-tool.visual-result .runtime-chat-method { margin-top: 0; }
.runtime-chat-sources { flex: 1 1 100%; margin: 4px 0; padding-inline-start: 20px; font-size: 13px; }
.runtime-chat-sources li + li { margin-top: 6px; }
.runtime-chat-sources strong { color: var(--text-primary); }
.runtime-chat-sources a { color: var(--color-primary); text-decoration: underline; }
.runtime-chat-review { flex: 1 1 100%; min-width: 0; overflow-wrap: anywhere; font-size: 13px; }
.runtime-chat-review p { margin: 4px 0; }
.runtime-chat-review ol { margin: 0; padding-inline-start: 22px; }
.runtime-chat-review li + li { margin-top: 8px; }
.runtime-chat-review blockquote { margin: 4px 0; padding-inline-start: 8px; border-inline-start: 2px solid var(--bg-divider); }
.runtime-material { display: grid; grid-template-columns: 1fr auto; gap: 6px; align-items: center; }
.runtime-pdf-range { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; font-size: 13px; }
.runtime-pdf-range > span { flex-basis: 100%; overflow-wrap: anywhere; }
.runtime-pdf-range input { width: 5em; color: inherit; background: var(--bg-secondary); }
.runtime-material textarea { grid-column: 1 / -1; width: 100%; color: inherit; background: var(--bg-secondary); }
.runtime-material-status { margin: 0 0 6px; color: var(--text-secondary); font-size: 12px; }
.runtime-chat-attachment {
  position: relative; display: grid; flex: 0 0 40px; min-height: 40px; place-items: center;
  border-radius: 10px; font-size: 22px; cursor: pointer;
}
.runtime-chat-attachment:focus-within { outline: 2px solid var(--color-primary); }
.runtime-chat-attachment:has(input:disabled) { opacity: .5; cursor: default; }
.runtime-chat-attachment input { position: absolute; inset: 0; width: 100%; opacity: 0; cursor: inherit; }
.runtime-chat-drawing { flex: 1 1 100%; min-width: 0; }
.runtime-chat-method { margin-top: 8px; min-width: 0; }
.runtime-chat-error { color: var(--red); font-size: 13px; }
.runtime-chat-wait { border-left: 3px solid var(--orange); padding-left: 10px; margin: 8px 0; }
.runtime-chat-row { display: flex; gap: 8px; }
.runtime-chat-row textarea { min-width: 0; flex: 1; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--bg-divider); background: var(--bg-content); color: inherit; font: inherit; resize: vertical; }
.runtime-chat-row button { padding: 8px 14px; border-radius: 8px; border: 1px solid var(--bg-divider); background: var(--color-primary); color: var(--color-on-primary); font-weight: 600; }
.runtime-chat-row button:disabled { opacity: .5; }
.runtime-chat-dock { position: sticky; bottom: 0; z-index: 2; padding: 8px 0 2px; background: var(--bg-primary); }
.runtime-chat-dock-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 6px; margin-block-end: 6px; }
.runtime-chat-composer { padding: 0; }
.runtime-reading-quote { display: flex; align-items: center; gap: 8px; margin: 0 0 6px 10px; color: var(--text-secondary); font-size: 13px; }
.runtime-chat-composer .runtime-chat-row { align-items: center; padding: 5px 5px 5px 10px; border: 1px solid var(--border-strong); border-radius: var(--radius-lg); background: var(--bg-secondary); }
.runtime-chat-composer .runtime-chat-row textarea { border: 0; background: transparent; padding: 8px 0; min-height: 24px; }
@media (max-width: 640px) {
  .runtime-chat-composer .runtime-chat-row textarea { min-height: 38px; line-height: 1.45; }
}
.runtime-chat-composer .runtime-chat-row button { height: 40px; min-width: 58px; padding: 0 14px; border: 0; border-radius: var(--radius-sm); background: var(--color-primary); }
.runtime-chat-composer small { display: block; margin-top: 6px; color: var(--text-secondary); }
@media (max-width: 640px) {
  .runtime-chat-head { flex-direction: column; }
  .runtime-chat-row { flex-wrap: wrap; }
  .runtime-chat-row select { flex: 1 1 100%; }
}
</style>
