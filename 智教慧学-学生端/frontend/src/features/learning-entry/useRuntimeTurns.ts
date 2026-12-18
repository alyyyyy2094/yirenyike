import { useRuntimeTransport } from './runtimeTransport'
import { nextTick, ref, type Ref } from 'vue'
import {
  RuntimeApiError,
  type RuntimeEvent,
  type RuntimeTurnSnapshot,
  type RuntimeTurnSummary,
  type RuntimeWaitOption,
} from '@/api/teachingRuntime'
import {
  extractRuntimeReply,
  type RuntimeChatMessage,
  type RuntimeTaskContext,
} from './runtimeChat'
import { summarizeRuntimeTrace } from './runtimeActivity'
import {
  applyLiveEvent, createLiveReply, type RuntimeLiveReply,
} from './runtimeLive'

interface RuntimeTurnsOptions {
  task: () => RuntimeTaskContext | null
  scopeVersion: () => number
  busy: () => boolean
  log: Ref<HTMLElement | null>
  error: Ref<string>
  capabilityState: Ref<Record<string, unknown>>
  lastStrategy: Ref<string>
}

/**
 * 单条对话的消息、等待卡和流式回合。
 *
 * 负责“提交后等待回合结束 -> 展示回复/等待/错误”，不负责会话列表、
 * 附件读取和正式命令开关。
 */
export function useRuntimeTurns(options: RuntimeTurnsOptions) {
  const { api: teachingRuntimeApi, stream: streamRuntimeEvents } = useRuntimeTransport()
  const messages = ref<RuntimeChatMessage[]>([])
  const liveReply = ref<RuntimeLiveReply | null>(null)
  const activeExecution = ref<string | null>(null)
  const activeTurn = ref<string | null>(null)
  const waitId = ref('')
  const waitPrompt = ref('')
  const waitOptions = ref<RuntimeWaitOption[]>([])
  const waitAllowFreeText = ref(true)
  const waitFreeTextLabel = ref('以上都不合适，自己说')
  const activeWaitSnapshot = ref<RuntimeTurnSnapshot | null>(null)
  const waitRevision = ref<number | undefined>()
  const pendingRequest = ref<{ key: string; id: string } | null>(null)
  let currentStream: AbortController | null = null

  function uid(): string {
    return typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`
  }

  function add(
    role: RuntimeChatMessage['role'],
    text: string,
    extra?: Partial<RuntimeChatMessage>,
    storedAt?: string | null,
    stableId?: string,
  ) {
    const message: RuntimeChatMessage = {
      id: stableId || uid(),
      role,
      text,
      at: storedAt === undefined ? new Date().toISOString() : storedAt ?? '',
      ...extra,
    }
    const existing = stableId ? messages.value.find(item => item.id === stableId) : undefined
    if (existing) Object.assign(existing, message)
    else messages.value.push(message)
    void nextTick(() => {
      if (storedAt === undefined && options.log.value) {
        options.log.value.scrollTop = options.log.value.scrollHeight
      }
    })
    return existing || message
  }

  function isPending(snapshot: RuntimeTurnSnapshot) {
    return snapshot.status === 'accepted' || snapshot.status === 'running'
  }

  function updateProgress(event: RuntimeEvent) {
    const live = liveReply.value
    if (!live) return
    const previous = live.text
    applyLiveEvent(live, event)
    if (live.text === previous) return
    const viewport = options.log.value
    if (viewport && viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight < 120) {
      void nextTick(() => {
        if (viewport) viewport.scrollTop = viewport.scrollHeight
      })
    }
  }

  async function waitForTurn(turnId: string, expectedScope: number): Promise<RuntimeTurnSnapshot> {
    const controller = new AbortController()
    currentStream?.abort()
    currentStream = controller
    activeTurn.value = turnId
    liveReply.value = createLiveReply()
    let cursor = 0
    try {
      let snapshot = await teachingRuntimeApi.snapshot(turnId)
      for (let attempt = 0; isPending(snapshot) && attempt < 3; attempt += 1) {
        if (expectedScope !== options.scopeVersion()) throw new Error('已切换对话')
        activeExecution.value = snapshot.execution_id || null
        let streamError: unknown
        try {
          cursor = Math.max(cursor, snapshot.event_floor || 0)
          await streamRuntimeEvents(turnId, cursor, (event) => {
            if (expectedScope !== options.scopeVersion() || currentStream !== controller || event.seq <= cursor) return
            cursor = event.seq
            updateProgress(event)
            if (event.execution_id) activeExecution.value = event.execution_id
          }, controller.signal)
        } catch (exc) {
          if (controller.signal.aborted) throw exc
          if (exc instanceof RuntimeApiError && exc.code === 'CURSOR_EXPIRED' && liveReply.value) {
            liveReply.value.notice = '事件游标已过期，正在从快照恢复…'
          }
          streamError = exc
        }
        snapshot = await teachingRuntimeApi.snapshot(turnId)
        if (isPending(snapshot) && streamError && attempt === 2) throw streamError
      }
      if (expectedScope !== options.scopeVersion()) throw new Error('已切换对话')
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
    return !runId || (options.task()?.runId === runId
      && !['paused', 'completed', 'ended'].includes(options.task()?.status ?? ''))
  }

  function activateWait(snapshot: RuntimeTurnSnapshot) {
    if (snapshot.wait?.status !== 'open' || !canActivateWait(snapshot)) return
    activeWaitSnapshot.value = snapshot
    waitId.value = snapshot.wait.wait_id
    waitRevision.value = snapshot.revision
    waitPrompt.value = snapshot.wait.prompt || '请补充信息后继续。'
    waitOptions.value = snapshot.wait.options || []
    waitAllowFreeText.value = snapshot.wait.allow_free_text ?? true
    waitFreeTextLabel.value = snapshot.wait.free_text_label || '输入回答'
  }

  function pauseWait() {
    if (options.busy() || !activeWaitSnapshot.value || activeWaitSnapshot.value.wait?.kind === 'approval') return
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
      options.capabilityState.value = snapshot.capability_state || {}
      options.lastStrategy.value = snapshot.strategy || ''
      activateWait(snapshot)
    }
    if (isPending(snapshot)) return
    let assistantIndex = 0
    const addReply = (text: string, extras?: Partial<RuntimeChatMessage>) => add(
      'assistant', text, extras, storedAt, `${snapshot.turn_id}:assistant:${assistantIndex++}`,
    )
    const details = {
      scenarioTurn: snapshot.turn_id,
      visualMode: typeof snapshot.result?.visual_mode === 'string'
        ? snapshot.result.visual_mode : undefined,
      tools: reply.tools,
      renderHints: snapshot.status === "finished" ? snapshot.result?.render_hints : undefined,
      activity: summarizeRuntimeTrace(reply.trace),
      tokens: reply.usage?.tokens,
      answerBasis: reply.answerBasis,
      offerBfsVerification: snapshot.status === 'finished' && snapshot.artifacts.some(artifact =>
        artifact.type === 'practice_feedback' && artifact.data?.coaching_verification === 'bfs'
        && artifact.data?.independent_passed === 2),
    }
    if (reply.waiting) {
      const text = snapshot.result?.response_text && reply.text !== reply.waitPrompt ? reply.text : ''
      addReply(text, details)
      if (!activate || snapshot.wait?.status !== 'open') {
        addReply(reply.waitPrompt, {
          suspendedWait: snapshot.wait?.status === 'open' && snapshot.wait.kind !== 'approval' ? snapshot : undefined,
        })
      }
    } else if (reply.error) {
      addReply(reply.text || reply.error, details)
      if (activate) options.error.value = reply.error
    } else if (snapshot.status === 'cancelled') {
      addReply('已停止这条回复。', details)
    } else if (reply.text || reply.tools.length) {
      addReply(reply.text, details)
    } else {
      addReply('运行时已完成，但没有返回可展示文本。', details)
    }
  }

  function refreshTurn(snapshot: RuntimeTurnSnapshot) {
    const existing = messages.value.find(item => item.id === `${snapshot.turn_id}:assistant:0`)
    if (!existing) return false
    const reply = extractRuntimeReply(snapshot)
    Object.assign(existing, {
      text: reply.text,
      tools: reply.tools,
      renderHints: snapshot.status === 'finished' ? snapshot.result?.render_hints : existing.renderHints,
      activity: summarizeRuntimeTrace(reply.trace),
      tokens: reply.usage?.tokens,
      answerBasis: reply.answerBasis,
      visualMode: typeof snapshot.result?.visual_mode === 'string'
        ? snapshot.result.visual_mode : existing.visualMode,
    })
    return true
  }

  function restoreMessages(rows: RuntimeTurnSummary[], older: boolean) {
    const previous = older ? messages.value : []
    messages.value = []
    const newest = rows[0]
    for (const row of [...rows].reverse()) {
      if (row.message) add('user', row.message, undefined, row.created_at, `${row.turn_id}:user`)
      if (row.snapshot) present(row.snapshot, !older && row === newest, row.updated_at ?? row.created_at)
    }
    messages.value.push(...previous)
    return newest?.snapshot
  }

  function resetTurns() {
    messages.value = []
    waitId.value = ''
    waitPrompt.value = ''
    waitOptions.value = []
    waitAllowFreeText.value = true
    waitFreeTextLabel.value = '以上都不合适，自己说'
    activeWaitSnapshot.value = null
    waitRevision.value = undefined
    activeTurn.value = null
    activeExecution.value = null
    pendingRequest.value = null
    liveReply.value = null
  }

  function abortStream() {
    currentStream?.abort()
  }

  return {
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
  }
}
