import type { AgentEventV2 } from '@/types/agent'
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'

const API_BASE = '/api'

export interface ChatHistoryItem {
  role: 'user' | 'assistant'
  content: string
}

export interface ChatChunk {
  content: string
  reasoning: string
}

export interface SuggestedQuestion {
  text: string
  node_id: string
  node_name: string
  node_type: string
  relation: 'upstream' | 'downstream' | 'both'
}

export interface LegacyAgentSSEEvent {
  type: 'tool_used' | 'tool_result' | 'content' | 'done' | 'error' | 'kg_hit' | 'suggested_questions'
  tool?: string
  query?: string
  preview?: string
  content?: string
  // kg_hit fields
  node_id?: string
  node_name?: string
  node_type?: string
  graph_name?: string
  // suggested_questions fields
  questions?: SuggestedQuestion[]
}

export type AgentSSEEvent = LegacyAgentSSEEvent | AgentEventV2

/**
 * 快速回答 — 流式调用
 */
export async function sendQuickMessage(
  message: string,
  history: ChatHistoryItem[],
  onChunk: (chunk: ChatChunk) => void,
  onDone: () => void,
  onError: (err: Error) => void,
  opts: { signal?: AbortSignal; questionId?: number } = {},
): Promise<void> {
  let session: ReturnType<typeof accountSnapshot> | undefined
  try {
    session = accountSnapshot()
    const token = session.token
    const body: Record<string, unknown> = { message, history }
    // 做题页自由提问带题目 id：backend 判定本题未提交时约束 AI 不直接剧透答案
    if (opts.questionId) body.question_id = opts.questionId
    const response = await fetch(`${API_BASE}/ai/chat/quick`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(body),
      signal: opts.signal,
    })

    if (!isCurrentAccount(session)) { await response.body?.cancel(); return }
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`)
    }

    const reader = response.body!.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { done, value } = await reader.read()
      if (!isCurrentAccount(session)) { await reader.cancel(); return }
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        const trimmed = line.trim()
        if (!trimmed || !trimmed.startsWith('data: ')) continue

        const data = trimmed.slice(6)
        if (data === '[DONE]') {
          onDone()
          return
        }

        try {
          const parsed = JSON.parse(data) as ChatChunk
          if (parsed.content || parsed.reasoning) {
            onChunk(parsed)
          }
        } catch {
          // 忽略解析错误
        }
      }
    }

    onDone()
  } catch (err) {
    if (session && !isCurrentAccount(session)) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    onError(err instanceof Error ? err : new Error(String(err)))
  }
}

/** 引导式问答的元信息（SSE meta 事件；策略册名与级别由 ai 服务端判定） */
export interface GuidedHintMeta {
  strategy: string
  strategy_name: string
  level: number | null
  lecture: boolean
}

/**
 * 引导式问答 — 流式调用（题目问答的引导模式；题目上下文与判分状态由服务端判定）
 */
export async function sendGuidedHint(
  questionId: number,
  opts: { level?: number; unveil?: boolean; repeat?: boolean; studentAnswer?: string },
  onMeta: (meta: GuidedHintMeta) => void,
  onChunk: (chunk: ChatChunk) => void,
  onDone: () => void,
  onError: (err: Error) => void,
  signal?: AbortSignal,
): Promise<void> {
  let session: ReturnType<typeof accountSnapshot> | undefined
  try {
    session = accountSnapshot()
    const token = session.token
    const body: Record<string, unknown> = {
      question_id: questionId,
      // 页面用0表示“看讲解”，接口级别仍须1~3；讲解态由unveil独立控制。
      level: opts.unveil ? 1 : (opts.level ?? 1),
      unveil: opts.unveil ?? false,
      repeat: opts.repeat ?? false,
    }
    if (opts.studentAnswer) body.student_answer = opts.studentAnswer
    const response = await fetch(`${API_BASE}/ai/chat/guided`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(body),
      signal,
    })

    if (!isCurrentAccount(session)) { await response.body?.cancel(); return }
    if (!response.ok) {
      const error = await response.json().catch(() => null)
      const message = typeof error?.detail === 'string' ? error.detail : `HTTP ${response.status}: ${response.statusText}`
      throw new Error(message)
    }

    const reader = response.body!.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let hasVisibleContent = false

    while (true) {
      const { done, value } = await reader.read()
      if (!isCurrentAccount(session)) { await reader.cancel(); return }
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        const trimmed = line.trim()
        if (!trimmed || !trimmed.startsWith('data: ')) continue

        const data = trimmed.slice(6)
        if (data === '[DONE]') {
          if (hasVisibleContent) onDone()
          else onError(new Error('AI 未返回提示内容，请重试'))
          return
        }

        try {
          const parsed = JSON.parse(data) as (ChatChunk & Partial<GuidedHintMeta> & { meta?: GuidedHintMeta; error?: string })
          if (parsed.meta) {
            onMeta(parsed.meta)
          } else if (parsed.error) {
            // 明牌错误事件（LLM 失败无降级空间）：以错误结束，不再等 [DONE]
            onError(new Error(parsed.error))
            return
          } else if (parsed.content || parsed.reasoning) {
            if (parsed.content?.trim()) hasVisibleContent = true
            onChunk(parsed)
          }
        } catch {
          // 忽略解析错误
        }
      }
    }

    onError(new Error('引导回复未完整返回，请重试'))
  } catch (err) {
    if (session && !isCurrentAccount(session)) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    onError(err instanceof Error ? err : new Error(String(err)))
  }
}

/**
 * 深度解答 — 流式调用（调用 DeepSeek）
 */
export async function sendDeepMessage(
  question: string,
  history: ChatHistoryItem[],
  onChunk: (chunk: ChatChunk) => void,
  onDone: () => void,
  onError: (err: Error) => void,
  sourceDocumentIds: number[] = [],
  signal?: AbortSignal,
): Promise<void> {
  let session: ReturnType<typeof accountSnapshot> | undefined
  try {
    session = accountSnapshot()
    const token = session.token
    // source_document_ids 非空 = 指定资料问答（backend 解析文件名后收敛 deep 检索域）
    const body: Record<string, unknown> = { question, history }
    if (sourceDocumentIds.length) body.source_document_ids = sourceDocumentIds
    const response = await fetch(`${API_BASE}/ai/chat/deep`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(body),
      signal,
    })

    if (!isCurrentAccount(session)) { await response.body?.cancel(); return }
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`)
    }

    const reader = response.body!.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { done, value } = await reader.read()
      if (!isCurrentAccount(session)) { await reader.cancel(); return }
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        const trimmed = line.trim()
        if (!trimmed || !trimmed.startsWith('data: ')) continue

        const data = trimmed.slice(6)
        if (data === '[DONE]') {
          onDone()
          return
        }

        try {
          const parsed = JSON.parse(data) as ChatChunk
          if (parsed.content || parsed.reasoning) {
            onChunk(parsed)
          }
        } catch {
          // 忽略解析错误
        }
      }
    }

    onDone()
  } catch (err) {
    if (session && !isCurrentAccount(session)) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    onError(err instanceof Error ? err : new Error(String(err)))
  }
}

/**
 * 智能体模式 Agent 对话 — 流式调用（支持工具调用）
 */
export async function sendAgentMessage(
  message: string,
  history: ChatHistoryItem[],
  kgGraphIds: number[],
  messageId: string,
  onEvent: (event: AgentSSEEvent) => void,
  onDone: () => void,
  onError: (err: Error) => void,
  signal?: AbortSignal,
): Promise<void> {
  let session: ReturnType<typeof accountSnapshot> | undefined
  try {
    session = accountSnapshot()
    const token = session.token
    const response = await fetch(`${API_BASE}/ai/agent/chat`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ message, history, kg_graph_ids: kgGraphIds, message_id: messageId }),
      signal,
    })

    if (!isCurrentAccount(session)) { await response.body?.cancel(); return }
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`)
    }

    const reader = response.body!.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    const processEventBlock = (block: string): boolean => {
      const data = block
        .split(/\r?\n/)
        .filter(line => line.startsWith('data:'))
        .map(line => line.slice(5).trimStart())
        .join('\n')

      if (!data) return false
      if (data === '[DONE]') {
        onDone()
        return true
      }

      try {
        onEvent(JSON.parse(data) as AgentSSEEvent)
      } catch (error) {
        console.warn('[Agent SSE] 无法解析事件', { data, error })
      }
      return false
    }

    while (true) {
      const { done, value } = await reader.read()
      if (!isCurrentAccount(session)) { await reader.cancel(); return }
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split(/\r?\n\r?\n/)
      buffer = blocks.pop() || ''

      for (const block of blocks) {
        if (processEventBlock(block)) return
      }
    }

    buffer += decoder.decode()
    if (buffer.trim() && processEventBlock(buffer)) return

    onDone()
  } catch (err) {
    if (session && !isCurrentAccount(session)) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    onError(err instanceof Error ? err : new Error(String(err)))
  }
}
