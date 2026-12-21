<script setup lang="ts">
import { explicitlyVisual } from '@/features/visual-apps/api'
import { useWorkspaceLabs } from './useWorkspaceLabs'
import {
  looksLikeWorkspaceModification,
  workspaceCandidateLabel,
  workspaceTargetLabel,
  type WorkspaceCandidate,
} from './workspaceTarget'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  runtimeRequestId,
  type RuntimeCommand,
  type RuntimeMaterial,
  type RuntimeConversation,
  type RuntimeReadingFocus,
  type RuntimeVisualFocus,
  type RuntimeTurnSnapshot,
} from '@/api/teachingRuntime'
import {
  extractRuntimeReply,
  isEchoedAnswer,
  runtimeChatCommand,
  type RuntimeChatKind,
  type RuntimeTaskContext,
} from './runtimeChat'
import StructureCanvasDialog from './StructureCanvasDialog.vue'
import type { VisualSpec } from '@/api/learningExamples'
import RuntimeMessageItem from './RuntimeMessageItem.vue'
import RuntimeLiveReply from './RuntimeLiveReply.vue'
import RuntimeComposer from './RuntimeComposer.vue'
import RuntimeChatHeader from './RuntimeChatHeader.vue'
import RuntimeTaskProgress from './RuntimeTaskProgress.vue'
import RuntimeFormalTool from './RuntimeFormalTool.vue'
import RuntimeReflectionTool from './RuntimeReflectionTool.vue'
import RuntimeChatStatus from './RuntimeChatStatus.vue'
import RuntimeSearchTool from './RuntimeSearchTool.vue'
import { useRuntimeConversations } from './useRuntimeConversations'
import { useRuntimeAttachment } from './useRuntimeAttachment'
import { useRuntimeFormal } from './useRuntimeFormal'
import { useRuntimeTurns } from './useRuntimeTurns'
import { useRuntimeTaskMode } from './useRuntimeTaskMode'
import { useRuntimeHistory } from './useRuntimeHistory'
import { useRuntimeReferences } from './useRuntimeReferences'
import { useRuntimeSubmissionError } from './useRuntimeSubmissionError'
import { useRuntimeSkillPrompt } from './useRuntimeSkillPrompt'
import { useGeneratedVisual } from './generated/useGeneratedVisual'
import { accountStorageKey, accountStudentId } from '@/utils/accountSession'
import { useAuthStore } from '@/stores/auth'
import RuntimeConversationDialog from './RuntimeConversationDialog.vue'

import { useRuntimeTransport } from './runtimeTransport'

const { api: teachingRuntimeApi } = useRuntimeTransport()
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

const auth = useAuthStore()
const route = useRoute()
const requestedSkill = computed(() => typeof route.query.skill_id === 'string' ? route.query.skill_id : '')
const returnSkill = computed(() => typeof route.query.return_skill_id === 'string' ? route.query.return_skill_id : '')
const requestedCourse = computed(() => Number(route.query.course_id) || null)
const diagnosticPrompt = computed(() => requestedSkill.value && (!requestedCourse.value || requestedCourse.value === props.courseId))

const conversation = ref('')
const conversationHistory = ref<InstanceType<typeof RuntimeConversationDialog>>()
const historyCursor = ref<number | undefined>()
const historyBusy = ref(false)
const conversationRevision = ref<number>()
const conversationInfo = ref<RuntimeConversation | null>(null)
const error = ref('')
const {
  conversations,
  historyQuery,
  archivedVisible,
  conversationsLoading,
  conversationsError,
  listOffset,
  moreConversations,
  renameDraft,
  editingTitle,
  savingConversation,
  conversationNotice,
  loadConversations,
  filterConversations,
  updateConversation,
  archiveConversation,
  resetConversations,
  invalidateListRequest,
} = useRuntimeConversations({
  courseId: () => props.courseId,
  conversation,
  conversationRevision,
  conversationInfo,
  scopeVersion: () => scopeVersion,
  selectedConversation: () => selectedConversation.value,
  isHistoryOpen: () => Boolean(conversationHistory.value?.isOpen()),
  error,
  onSelect: (id, restoreLast) => selectConversation(id, restoreLast),
})
const selectedConversation = computed(() => conversationInfo.value?.id === conversation.value
  ? conversationInfo.value
  : conversations.value.find(item => item.id === conversation.value) ?? null)
const legacy = computed(() => {
  const student = auth.user?.id ?? accountStudentId()
  return student && props.courseId ? 'course:' + student + ':' + props.courseId : ''
})
let scopeVersion = 0
const capabilityState = ref<Record<string, unknown>>({})
const lastStrategy = ref('')
const log = ref<HTMLElement | null>(null)
let parkTaskWaitRef: () => void = () => {}
const {
  taskContextEnabled,
  switchingTaskMode,
  task,
  persistTaskMode,
  setTaskContextEnabled,
  toggleTaskMode,
  restoreTaskMode,
  initializeTaskMode,
  setLatestTurnRunId,
  getTaskModeRevision,
} = useRuntimeTaskMode({
  courseId: () => props.courseId,
  conversation,
  taskContext: () => props.taskContext,
  initialTaskRequested: Boolean(props.initialTaskRequested),
  suspendTask: props.suspendTask,
  busy: () => busy.value,
  historyBusy: () => historyBusy.value,
  scopeVersion: () => scopeVersion,
  parkTaskWait: () => parkTaskWaitRef(),
  emitTaskMode: enabled => emit('taskModeChange', enabled),
})
const {
  messages,
  liveReply,
  activeExecution,
  activeTurn,
  waitId,
  waitPrompt,
  waitOptions,
  waitAllowFreeText,
  waitFreeTextLabel,
  activeWaitSnapshot,
  waitRevision,
  pendingRequest,
  add,
  isPending,
  updateProgress,
  waitForTurn,
  canActivateWait,
  activateWait,
  pauseWait,
  parkTaskWait,
  present,
  refreshTurn,
  restoreMessages,
  resetTurns,
  abortStream,
} = useRuntimeTurns({
  task: () => task.value,
  scopeVersion: () => scopeVersion,
  busy: () => busy.value,
  log,
  error,
  capabilityState,
  lastStrategy,
})
parkTaskWaitRef = parkTaskWait
const generatedVisual = useGeneratedVisual({
  scopeVersion: () => scopeVersion,
  refreshTurn,
})
const visualPending = generatedVisual.pending
const visualFallbacks = generatedVisual.fallbacks
const {
  labTriggers, visualErrors, onManualVisual, retryManualVisual, maybeAutoVisual, startEarly, resetLabs,
  workspaceTarget, workspaceCandidates, workspaceLoading, workspaceChoice, workspaceNotice, workspaceError,
  workspaceBusy, workspaceRetryable, workspaceQueuedCount,
  inspectWorkspaceTurn, selectWorkspaceTarget, clearWorkspaceTarget, cancelWorkspaceChoice,
  chooseWorkspaceTarget, submitWorkspaceModification, cancelWorkspaceModification,
  retryWorkspaceModification, restoreWorkspaceTarget, removeWorkspaceTurn, resumeWorkspaceQueue,
} = useWorkspaceLabs(generatedVisual, () => scopeVersion,
  () => !waitId.value && !selectedConversation.value?.archived_at,
  {
    targetStorageKey: () => {
      if (!props.courseId || !conversation.value) return null
      return accountStorageKey(`workspace-target:${props.courseId}:${conversation.value}`)
    },
  })
const knownWorkspaceTurns = new Set<string>()
let sending = false
const workspaceTargetLabelText = computed(() => workspaceTarget.value ? workspaceTargetLabel(workspaceTarget.value) : '')
const workspaceChoiceEntries = computed(() => (workspaceChoice.value?.candidates ?? []).map(candidate => ({
  candidate,
  label: workspaceCandidateLabel(candidate),
})))
watch(() => messages.value.map(item => item.scenarioTurn).filter((id): id is string => !!id), ids => {
  const current = new Set(ids)
  if (!current.size) {
    knownWorkspaceTurns.clear()
    return
  }
  for (const turn of [...knownWorkspaceTurns]) {
    if (!current.has(turn)) removeWorkspaceTurn(turn)
  }
  knownWorkspaceTurns.clear()
  for (const turn of current) knownWorkspaceTurns.add(turn)
})
function workspaceModificationRequested(text: string) {
  return looksLikeWorkspaceModification(text) && !explicitlyVisual(text)
}
function workspaceTurnIds() {
  const ids: string[] = []
  for (const item of messages.value) {
    const id = item.scenarioTurn
    if (id && !ids.includes(id)) ids.push(id)
  }
  return ids
}
function inspectWorkspaceTargets(turnId: string) {
  void inspectWorkspaceTurn(turnId)
}
function activateWorkspaceTarget(candidate: WorkspaceCandidate) {
  void selectWorkspaceTarget(candidate)
}
function chooseWorkspaceChoice(candidate: WorkspaceCandidate) {
  void chooseWorkspaceTarget(candidate)
}
function retryWorkspaceRequest() {
  void retryWorkspaceModification()
}
function continueWorkspaceQueue() {
  resumeWorkspaceQueue()
}
const draft = ref('')
const askFocus = ref<RuntimeVisualFocus | null>(null)
function quoteQuestion(question: string, focus?: RuntimeVisualFocus) {
  askFocus.value = focus ?? null
  draft.value = draft.value ? draft.value + '\n' + question : question
  void nextTick(() => composer.value?.focus())
}
const composer = ref<InstanceType<typeof RuntimeComposer>>()
const referenceSearch = ref<InstanceType<typeof RuntimeSearchTool>>()
const referenceQuery = ref('')
const reflectionEntry = ref<InstanceType<typeof RuntimeReflectionTool>>()
const readingQuote = ref<(RuntimeReadingFocus & { runId: string; label: string }) | null>(null)
const activeReadingQuote = computed(() => {
  const quote = readingQuote.value
  const current = task.value
  return quote && current?.runId === quote.runId
    && current.activityId === quote.activity_id && current.activityMode === 'learn'
    ? quote : null
})
const kind = ref<RuntimeChatKind>('auto')
const busy = ref(false)
const {
  material,
  materialStatus,
  materialBusy,
  pdfSelection,
  chooseMaterial,
  readPdfSelection,
  clearMaterial,
  resetAttachment,
} = useRuntimeAttachment({
  busy: () => busy.value,
  waitId: () => waitId.value,
  scopeVersion: () => scopeVersion,
})
const {
  formalEnabled,
  formalPending,
  formalActions,
  submitChoice,
  submitFields,
  submitTreeOrder,
  submitText,
  submitAnswer,
  submitFieldLabels,
  submitOptions,
  submitReady,
  clearSubmitAnswer,
  loadFormalRollout,
  formalLabel,
  formalAttemptAvailable,
  requestFormal,
  executeFormal,
  resetFormal,
} = useRuntimeFormal({
  courseId: () => props.courseId,
  task: () => task.value,
  busy: () => busy.value,
  error,
  runCommand: (command, label) => runCommand(command, label),
  onTaskChanged: () => emit('taskChanged'),
})
const { loadHistory, syncConversationInfo } = useRuntimeHistory({
  courseId: () => props.courseId,
  conversation,
  conversationInfo,
  conversationRevision,
  scopeVersion: () => scopeVersion,
  historyBusy,
  historyCursor,
  error,
  log,
  readingQuote,
  selectedConversation: () => selectedConversation.value,
  busy,
  taskModeRevision: () => getTaskModeRevision(),
  restoreTaskMode,
  setLatestTurnRunId,
  restoreMessages,
  present,
  waitForTurn,
  isPending,
  canActivateWait,
  onEmpty: message => {
    selectConversation('')
    conversationNotice.value = message
    void loadConversations()
  },
})
const { handleSubmissionError } = useRuntimeSubmissionError({
  scopeVersion: () => scopeVersion,
  error,
  hasPendingRequest: () => Boolean(pendingRequest.value),
  conversation,
  syncConversationInfo,
})
const canvasDialog = ref<InstanceType<typeof StructureCanvasDialog>>()
const canvasDraftKey = ref(0)
const canvasBaseTurn = ref('')
function openCanvas(turnId = '', spec?: VisualSpec) {
  canvasBaseTurn.value = turnId
  canvasDialog.value?.open(spec)
}
function quoteReading(activityId: string, focusId: string, label: string) {
  const current = task.value
  if (!current || current.activityId !== activityId || current.activityMode !== 'learn' || busy.value) return
  readingQuote.value = { runId: current.runId, activity_id: activityId, focus_id: focusId, label }
  void nextTick(() => composer.value?.focus())
}

async function runCommand(command: RuntimeCommand, label: string, clearDraft = false,
                          visualSpec: Record<string, unknown> | null = null,
                          forcedCapability?: string, exampleId: string | null = null,
                          attachment?: RuntimeMaterial, quote?: NonNullable<typeof readingQuote.value>,
                          visualFocus?: RuntimeVisualFocus): Promise<boolean> {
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
    const key = JSON.stringify([conversation.value, command, label, visualSpec, forcedCapability,
      exampleId, attachment, task.value?.runId, quote?.focus_id, visualFocus])
    if (pendingRequest.value?.key !== key) {
      pendingRequest.value = { key, id: runtimeRequestId('preview-chat') }
      add('user', quote ? label + '\n\n引用：' + quote.label : attachment ? label + '\n\n附件：' + attachment.name : label)
    }
    const accepted = await teachingRuntimeApi.accept({
      course_id: props.courseId,
      conversation_id: conversation.value,
      request_id: pendingRequest.value.id,
      message: label,
      material: attachment,
      capability: forcedCapability || 'auto',
      visual_spec: visualSpec,
      example_id: exampleId,
      command,
      run_id: task.value?.runId ?? null,
      section_uid: task.value?.sectionUid ?? null,
      reading_focus: quote ? { activity_id: quote.activity_id, focus_id: quote.focus_id } : undefined,
      visual_focus: visualFocus,
      expected_revision: conversationRevision.value,
    })
    if (expectedScope !== scopeVersion) return false
    pendingRequest.value = null
    conversationRevision.value = accepted.revision
    const early = clearDraft && !waitId.value && !task.value && !keepWait && !attachment
      && !visualFocus && explicitlyVisual(label)
      ? startEarly(accepted.turn_id) : undefined
    const modifying = clearDraft && !keepWait && !attachment && !visualFocus
      && workspaceModificationRequested(label)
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
    if (early) void early(snapshot)
    else if (!modifying) void maybeAutoVisual(snapshot)
    void loadConversations()
    return !error.value && (!referenceLookup || snapshot.status === 'finished')
  } catch (exc) {
    await handleSubmissionError(exc, expectedScope)
    return false
  } finally {
    if (expectedScope === scopeVersion) busy.value = false
  }
}

const { submitReferenceSearch, findReadingReferences } = useRuntimeReferences({
  task: () => task.value,
  materialBusy,
  scopeVersion: () => scopeVersion,
  log,
  referenceQuery,
  closeSearch: () => referenceSearch.value?.close(),
  runCommand: (command, label, clearDraft, visualSpec, forcedCapability) =>
    runCommand(command, label, clearDraft, visualSpec, forcedCapability),
})
const { creatingTarget, confirmSkillPractice } = useRuntimeSkillPrompt({
  requestedSkill,
  conversation,
  busy,
  newConversation,
  runCommand: (command, label) => runCommand(command, label),
})
defineExpose({ quoteReading, findReadingReferences, enableTaskMode: () => setTaskContextEnabled(true) })

async function send() {
  if (sending) return
  const content = draft.value.trim()
  if (!content || historyBusy.value || materialBusy.value || switchingTaskMode.value) return
  sending = true
  try {
    const focus = askFocus.value
    askFocus.value = null
    if (activeWaitSnapshot.value && !canActivateWait(activeWaitSnapshot.value)) parkTaskWait()
    if (activeReadingQuote.value) {
      // 阅读位置与图上选点互斥；阅读引用优先，丢弃本轮的图焦点。
      await runCommand({ kind: 'auto', arguments: {} }, content, true, null, 'tutor', null, undefined,
        activeReadingQuote.value)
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
    if (kind.value !== 'note' && !attachment && !waitId.value && workspaceModificationRequested(content)) {
      const turns = workspaceTurnIds()
      void submitWorkspaceModification(content, { turns })
    }
    await runCommand(runtimeChatCommand(kind.value, content), content, true, null, undefined, null,
      attachment ? { ...attachment, text: attachment.text.trim() } : undefined, undefined, focus ?? undefined)
  } finally {
    sending = false
  }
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
    if (pendingRequest.value?.key !== key) {
      pendingRequest.value = { key, id: runtimeRequestId('preview-chat-resume') }
      if (!messages.value.some(item => item.suspendedWait?.wait?.wait_id === pendingWaitId)) {
        add('assistant', waitPrompt.value)
      }
      add('user', answer || waitOptions.value.find(item => item.id === selected)?.label || '继续')
    }
    const resumed = await teachingRuntimeApi.resume(pendingWaitId, {
      request_id: pendingRequest.value.id,
      expected_revision: waitRevision.value,
      ...(selected ? { selected_option: selected } : {}),
      ...(answer ? { answer } : {}),
    })
    if (expectedScope !== scopeVersion) return false
    pendingRequest.value = null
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
    maybeAutoVisual(snapshot)
    return !error.value
  } catch (exc) {
    await handleSubmissionError(exc, expectedScope)
    return false
  } finally {
    if (expectedScope === scopeVersion) busy.value = false
  }
}

function reset(keepComposer = false) {
  resetTurns()
  error.value = ''
  resetLabs()
  knownWorkspaceTurns.clear()
  if (!keepComposer) {
    referenceQuery.value = ''
    referenceSearch.value?.close()
    resetAttachment()
    readingQuote.value = null
  }
  resetFormal()
  capabilityState.value = {}
}

function rememberConversation() {
  const key = accountStorageKey('runtime-conversation:' + props.courseId)
  if (key) localStorage.setItem(key, conversation.value)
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
  setLatestTurnRunId(null)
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
  abortStream()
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

function selectConversation(id: string, restoreLast = false) {
  scopeVersion += 1
  if (id !== conversation.value) canvasDraftKey.value += 1
  abortStream()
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
  setLatestTurnRunId(null)
  restoreTaskMode(null)
  rememberConversation()
  void restoreWorkspaceTarget()
  void loadHistory(false, restoreLast)
}

function reloadConversation() {
  reset()
  void restoreWorkspaceTarget()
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
  conversationHistory.value?.close()
  const key = accountStorageKey('runtime-conversation:' + props.courseId)
  initializeTaskMode()
  resetConversations()
  const origin = route.query.conversation_id
  const fromEvidence = typeof origin === 'string' && origin.startsWith('chat-')
    && (!requestedCourse.value || requestedCourse.value === props.courseId)
  selectConversation(fromEvidence ? origin : key ? localStorage.getItem(key) || '' : '', true)
  void loadConversations()
}

function onStorage(event: StorageEvent) {
  if (event.key === 'token') {
    resetLabs(true)
    invalidateListRequest()
    conversationHistory.value?.close()
    resetConversations()
    selectConversation('')
  }
}

onMounted(() => {
  initializeConversation()
  window.addEventListener('storage', onStorage)
  void loadFormalRollout()
})
onBeforeUnmount(() => {
  scopeVersion += 1
  resetLabs(true)
  invalidateListRequest()
  abortStream()
  window.removeEventListener('storage', onStorage)
})
watch([() => props.courseId, () => auth.sessionVersion], () => {
  resetLabs(true)
  initializeConversation()
  formalEnabled.value = false
  void loadFormalRollout()
})
watch(() => props.taskContext?.attemptId, () => {
  resetFormal()
})
</script>

<template>
  <section class="runtime-chat" aria-label="学习助手">
    <RuntimeChatHeader
      :conversation="conversation" :title="selectedConversation?.title ?? ''" :legacy="legacy"
      :busy="busy" :history-busy="historyBusy" :has-live-reply="!!liveReply"
      :has-task="!!props.taskContext" :task-mode="taskContextEnabled"
      :switching-task-mode="switchingTaskMode" :active-execution="activeExecution"
      :return-skill="returnSkill" :course-id="courseId" :diagnostic-prompt="!!diagnosticPrompt"
      :creating-target="creatingTarget" @toggle-task-mode="toggleTaskMode"
      @cancel-active="cancelActive" @confirm-skill-practice="confirmSkillPractice"
    />
    <RuntimeConversationDialog
      ref="conversationHistory" :course-id="courseId" :rows="conversations"
      :current-id="conversation" :legacy-id="legacy" :query="historyQuery"
      :include-archived="archivedVisible" :loading="conversationsLoading"
      :error="conversationsError" :has-more="moreConversations"
      :has-actions="!!selectedConversation" :selected="selectedConversation"
      :editing-title="editingTitle" :rename-draft="renameDraft" :saving="savingConversation"
      @filter="filterConversations" @select="openStoredConversation" @more="loadConversations(true)"
      @archive="archiveConversation" @save-title="updateConversation({ title: renameDraft.trim() })"
      @toggle-archive="updateConversation({ archived: !selectedConversation?.archived_at })"
      @edit-title="renameDraft = selectedConversation?.title ?? ''; editingTitle = true"
      @cancel-edit="editingTitle = false" @update:rename-draft="renameDraft = $event"
    />

    <div ref="log" class="runtime-chat-log" :class="{ 'quiet-log': task && !messages.length && !historyBusy }" role="log" aria-live="polite">
      <button v-if="historyCursor" class="runtime-chat-icon" type="button" :disabled="historyBusy" @click="loadHistory(true)">
        {{ historyBusy ? '正在加载更早的消息…' : '加载更早的消息' }}
      </button>
      <p v-if="historyBusy && !messages.length" class="runtime-chat-empty" role="status">正在恢复对话…</p>
      <div v-else-if="!task && !messages.length" class="runtime-chat-empty">
        <span class="assistant-label">学习助手</span>
        <strong>从一个问题或学习目标开始</strong>
        <p>可以提问，也可以指定一个小节开始带练。</p>
      </div>
      <RuntimeMessageItem
        v-for="item in messages"
        :key="item.id"
        :item="item"
        :course-id="courseId"
        :wait-id="waitId"
        :busy="busy"
        :history-busy="historyBusy"
        :archived="!!selectedConversation?.archived_at"
        :task-mode="taskContextEnabled"
        :can-start-goal="!!canStartGoal"
        :can-activate-wait="canActivateWait"
        :lab-trigger="labTriggers[item.scenarioTurn || '']"
        :visual-pending="!!visualPending[item.scenarioTurn || '']"
        :visual-error="visualErrors[item.scenarioTurn || ''] || ''"
        :visual-fallback="visualFallbacks[item.scenarioTurn || ''] || null"
        :workspace-target="workspaceTarget"
        :workspace-candidates="workspaceCandidates[item.scenarioTurn || ''] || []"
        :workspace-loading="!!workspaceLoading[item.scenarioTurn || '']"
        :workspace-busy="workspaceBusy"
        @ask="quoteQuestion"
        @verify-bfs="emit('verifyBfs')"
        @activate-wait="activateWait"
        @generate-visual="onManualVisual"
        @retry-visual="retryManualVisual"
        @inspect-targets="inspectWorkspaceTargets"
        @select-target="activateWorkspaceTarget"
        @clear-target="clearWorkspaceTarget"
      />
      <RuntimeLiveReply v-if="liveReply" :reply="liveReply" :turn-id="activeTurn || ''" />
    </div>

    <section v-if="workspaceTarget || workspaceChoice || workspaceNotice || workspaceError || workspaceRetryable"
      class="runtime-workspace-target-bar" role="region" aria-label="实验修改目标" data-testid="workspace-target-bar">
      <template v-if="workspaceChoice">
        <p class="runtime-workspace-target-prompt" role="status">
          有多个可用实验，请选择要修改的实验；未选择前不会改动任何旧实验。
        </p>
        <p v-if="workspaceChoice.instruction" class="runtime-workspace-target-instruction">
          修改：{{ workspaceChoice.instruction }}
        </p>
        <div class="runtime-workspace-target-options" role="group" aria-label="选择要修改的实验">
          <button v-for="entry in workspaceChoiceEntries"
            :key="entry.candidate.sourceTurn + ':' + entry.candidate.appId + ':' + entry.candidate.version"
            type="button" class="runtime-workspace-target-option" @click="chooseWorkspaceChoice(entry.candidate)">
            {{ entry.label }}
          </button>
          <button type="button" class="runtime-workspace-target-cancel" @click="cancelWorkspaceChoice">取消修改</button>
        </div>
      </template>
      <template v-else-if="workspaceTarget">
        <p class="runtime-workspace-target-current">
          当前修改目标：<strong>{{ workspaceTargetLabelText }}</strong>
        </p>
        <div class="runtime-workspace-target-actions">
          <span v-if="workspaceBusy" role="status">正在处理修改…</span>
          <button v-if="workspaceBusy" type="button" class="runtime-workspace-target-cancel" @click="cancelWorkspaceModification">取消修改</button>
          <button v-else type="button" class="runtime-workspace-target-cancel" @click="clearWorkspaceTarget">取消目标</button>
          <button v-if="workspaceQueuedCount > 0" type="button" class="runtime-workspace-target-resume"
            @click="continueWorkspaceQueue">继续后续修改（{{ workspaceQueuedCount }}）</button>
        </div>
      </template>
      <p v-if="workspaceNotice" class="runtime-workspace-target-notice" role="status">{{ workspaceNotice }}</p>
      <p v-if="workspaceError" class="runtime-workspace-target-error" role="alert">{{ workspaceError }}</p>
      <button v-if="workspaceRetryable" type="button" class="runtime-workspace-target-retry"
        @click="retryWorkspaceRequest">重试修改</button>
    </section>

    <RuntimeChatStatus
      :archived="!!selectedConversation?.archived_at" :notice="conversationNotice"
      :error="error" :conversation="conversation" :busy="busy" :active-turn="activeTurn"
      :wait-id="waitId" :wait-prompt="waitPrompt" :wait-options="waitOptions"
      :wait-allow-free-text="waitAllowFreeText" :wait-free-text-label="waitFreeTextLabel"
      :wait-kind="activeWaitSnapshot?.wait?.kind ?? null"
      @restore-conversation="updateConversation({ archived: false })"
      @reload-conversation="reloadConversation" @resume-wait="resumeWait" @pause-wait="pauseWait"
    />

    <slot />

    <RuntimeComposer
      v-model:draft="draft" v-model:material="material" v-model:pdf-selection="pdfSelection"
      :course-id="courseId" :busy="busy" :history-busy="historyBusy" :material-busy="materialBusy"
      :wait-id="waitId" :wait-allow-free-text="waitAllowFreeText" :task-active="!!task"
      :archived="!!selectedConversation?.archived_at" :material-status="materialStatus"
      :reading-quote-label="activeReadingQuote?.label ?? ''"
      @send="send" @new-conversation="newConversation" @show-conversations="showConversations"
      @choose-material="chooseMaterial" @read-pdf-selection="readPdfSelection"
      @clear-reading-quote="readingQuote = null" @clear-material="clearMaterial"
    >

      <div v-if="courseId" class="runtime-chat-tools">
        <RuntimeSearchTool
          ref="referenceSearch"
          v-model:query="referenceQuery"
          :busy="busy"
          :material-busy="materialBusy"
          :history-busy="historyBusy"
          :switching-task-mode="switchingTaskMode"
          :archived="!!selectedConversation?.archived_at"
          @submit="submitReferenceSearch"
        />
        <RuntimeTaskProgress
          v-if="task"
          :task="task"
          :busy="busy"
          :capability-state="capabilityState"
          :last-strategy="lastStrategy"
          :course-id="courseId"
          @read-evidence="readEvidence"
          @read-source="readSource"
          @list-runs="listRuns"
          @open-diagnosis="openDiagnosis"
          @open-history="openHistory"
        />

        <button class="runtime-tool-trigger" type="button" aria-haspopup="dialog" @click="openCanvas()">添加图或表</button>
        <StructureCanvasDialog :key="`${courseId}:${auth.sessionVersion}:${canvasDraftKey}`" ref="canvasDialog" :disabled="busy"
          @submit="runVisual" />

        <RuntimeReflectionTool
          ref="reflectionEntry"
          :course-id="courseId"
          :run-id="props.taskContext?.runId ?? null"
        />

        <RuntimeFormalTool
          v-if="task && formalEnabled"
          :task="task"
          :busy="busy"
          :enabled="formalEnabled"
          :actions="formalActions"
          :pending="formalPending"
          :pending-label="formalPending ? formalLabel(formalPending) : ''"
          :submit-choice="submitChoice"
          :submit-fields="submitFields"
          :submit-tree-order="submitTreeOrder"
          :submit-text="submitText"
          :field-labels="submitFieldLabels"
          :options="submitOptions"
          :ready="submitReady"
          :attempt-available="formalAttemptAvailable"
          @update:submit-choice="submitChoice = $event"
          @update:submit-field="(label, value) => submitFields[label] = value"
          @update:submit-tree-order="submitTreeOrder = $event"
          @update:submit-text="submitText = $event"
          @request="requestFormal"
          @execute="executeFormal"
          @cancel="formalPending = ''"
        />
      </div>
    </RuntimeComposer>
  </section>
</template>

<style scoped src="./runtimeChatPanel.css"></style>
<style scoped>
.runtime-workspace-target-bar {
  min-width: 0; margin: 4px 0; padding: 8px 10px;
  border: 1px solid var(--bg-divider); border-radius: 10px;
  background: var(--bg-secondary); color: var(--text-primary);
  font-size: 12.5px; line-height: 1.6; overflow-wrap: anywhere;
}
.runtime-workspace-target-bar p { margin: 0 0 4px; }
.runtime-workspace-target-bar p:last-child { margin-bottom: 0; }
.runtime-workspace-target-prompt { color: var(--text-secondary); }
.runtime-workspace-target-instruction { color: var(--text-secondary); }
.runtime-workspace-target-current strong { color: var(--color-primary); }
.runtime-workspace-target-options, .runtime-workspace-target-actions {
  display: flex; flex-wrap: wrap; align-items: center; gap: 6px; min-width: 0;
}
.runtime-workspace-target-bar button {
  box-sizing: border-box; max-width: 100%; min-height: 28px; padding: 4px 9px;
  border: 1px solid var(--bg-divider); border-radius: 8px;
  background: transparent; color: inherit; font: inherit; cursor: pointer;
  overflow-wrap: anywhere; text-align: left;
}
.runtime-workspace-target-bar button:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
.runtime-workspace-target-option { background: var(--bg-content) !important; }
.runtime-workspace-target-cancel { color: var(--text-secondary); }
.runtime-workspace-target-error { color: var(--orange); }
.runtime-workspace-target-notice { color: var(--text-secondary); }
.runtime-workspace-target-retry { margin-top: 4px; color: var(--color-primary); }
@media (max-width: 540px) {
  .runtime-workspace-target-bar button { min-height: 38px; }
}
</style>
