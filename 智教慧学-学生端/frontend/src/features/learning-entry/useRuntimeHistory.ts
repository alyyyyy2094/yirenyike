import { useRuntimeTransport } from './runtimeTransport'
import { nextTick, type Ref } from 'vue'
import {
  runtimeHttpError,
  type RuntimeConversation,
  type RuntimeReadingFocus,
  type RuntimeTurnSnapshot,
  type RuntimeTurnSummary,
} from '@/api/teachingRuntime'
import type { RuntimeChatMessage } from './runtimeChat'

interface RuntimeHistoryOptions {
  courseId: () => number | null
  conversation: Ref<string>
  conversationInfo: Ref<RuntimeConversation | null>
  conversationRevision: Ref<number | undefined>
  scopeVersion: () => number
  historyBusy: Ref<boolean>
  historyCursor: Ref<number | undefined>
  error: Ref<string>
  log: Ref<HTMLElement | null>
  readingQuote: Ref<(RuntimeReadingFocus & { runId: string; label: string }) | null>
  selectedConversation: () => RuntimeConversation | null
  busy: Ref<boolean>
  taskModeRevision: () => number
  restoreTaskMode: (latestRunId: string | null) => void
  setLatestTurnRunId: (runId: string | null) => void
  restoreMessages: (rows: RuntimeTurnSummary[], older: boolean) => RuntimeTurnSnapshot | null | undefined
  present: (snapshot: RuntimeTurnSnapshot, activate?: boolean, storedAt?: string | null) => void
  waitForTurn: (turnId: string, expectedScope: number) => Promise<RuntimeTurnSnapshot>
  isPending: (snapshot: RuntimeTurnSnapshot) => boolean
  canActivateWait: (snapshot: RuntimeTurnSnapshot) => boolean
  onEmpty: (message: string) => void
}

/**
 * 对话历史恢复：拉取最近/更早回合，恢复消息、等待卡和阅读引用。
 *
 * 只负责历史读取与锚点滚动；发送、流式回合和对话列表 CRUD 仍由面板持有。
 */
export function useRuntimeHistory(options: RuntimeHistoryOptions) {
  const { api: teachingRuntimeApi } = useRuntimeTransport()
  function scrollViewport() {
    return options.log.value?.closest<HTMLElement>('.conversation-scroll') ?? options.log.value
  }

  async function syncConversationInfo(id: string, expectedScope: number) {
    if (!id.startsWith('chat-')) return null
    const row = await teachingRuntimeApi.conversation(id)
    if (expectedScope !== options.scopeVersion() || id !== options.conversation.value) return null
    options.conversationInfo.value = row
    options.conversationRevision.value = Math.max(options.conversationRevision.value ?? 0, row.revision)
    return row
  }

  async function loadHistory(older = false, restoreLast = false) {
    if (!options.courseId() || !options.conversation.value) return
    const expectedScope = options.scopeVersion()
    const id = options.conversation.value
    const courseId = options.courseId()!
    options.historyBusy.value = true
    const modeAtStart = options.taskModeRevision()
    try {
      if (!older) {
        const info = await syncConversationInfo(id, expectedScope)
        if (expectedScope !== options.scopeVersion()) return
        if (restoreLast && info?.archived_at) {
          options.onEmpty('上次的对话已归档。可以直接发送新消息，或在对话列表中查看归档记录。')
          return
        }
      }
      const rows = await teachingRuntimeApi.list(
        courseId,
        20,
        id,
        older ? options.historyCursor.value : undefined,
      )
      if (expectedScope !== options.scopeVersion()) return
      const anchor = older ? options.log.value?.querySelector('.runtime-chat-message') : null
      const oldTop = anchor?.getBoundingClientRect().top
      if (!older) {
        const latestRunId = rows[0]?.snapshot?.task_context?.run_id ?? null
        options.setLatestTurnRunId(latestRunId)
        if (modeAtStart === options.taskModeRevision()) options.restoreTaskMode(latestRunId)
      }
      const latest = options.restoreMessages(rows, older)
      options.historyCursor.value = rows.length === 20 ? rows[rows.length - 1].revision : undefined
      if (anchor && oldTop !== undefined) {
        await nextTick()
        const viewport = scrollViewport()
        if (expectedScope === options.scopeVersion() && anchor.isConnected && viewport) {
          viewport.scrollTop += anchor.getBoundingClientRect().top - oldTop
        }
      }
      if (!older) {
        const context = latest?.task_context
        if (context?.run_id && context.reading_focus) {
          const { activity_id, focus_id, label } = context.reading_focus
          options.readingQuote.value = { runId: context.run_id, activity_id, focus_id, label }
        }
        options.conversationRevision.value = Math.max(
          options.conversationRevision.value ?? 0,
          rows[0]?.revision ?? 0,
        )
        if (latest && options.isPending(latest) && options.canActivateWait(latest)
          && !options.selectedConversation()?.archived_at) {
          options.busy.value = true
          const settled = await options.waitForTurn(latest.turn_id, expectedScope)
          if (expectedScope === options.scopeVersion()) options.present(settled)
        }
      }
    } catch (exc) {
      if (expectedScope !== options.scopeVersion()) return
      const problem = runtimeHttpError(exc)
      if (restoreLast && problem?.status === 404) {
        options.onEmpty('上次的对话已找不到，可以直接发送新消息。')
      } else {
        options.error.value = problem?.message ?? String(exc)
      }
    } finally {
      if (expectedScope === options.scopeVersion()) {
        options.historyBusy.value = false
        if (!older) options.busy.value = false
      }
    }
  }

  return { loadHistory, syncConversationInfo }
}
