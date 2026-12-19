/**
 * 学习过程事件上报（EP-1）：白名单事件、原生 fetch keepalive、失败安静丢弃。
 * 身份只由登录令牌决定；不缓存、不重试、不弹错。
 */
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'
import {
  isProcessRecordingEnabled, whenProcessRecordingReady,
} from '@/utils/processRecording'

export type ProcessEventType =
  | 'question_opened'
  | 'answer_changed'
  | 'hint_viewed'
  | 'explanation_viewed'
  | 'self_assessment'
  | 'ability_check'
  | 'misconception_feedback'
  | 'review_recalled'
  | 'review_rated'

export type ProcessSourceType = 'practice' | 'operation' | 'review' | 'runtime' | 'study'

export interface ProcessEventInput {
  event_type: ProcessEventType
  source_type: ProcessSourceType
  source_id?: string | number | null
  course_id?: number | null
  kg_id?: number | null
  kg_node_uid?: string | null
  kg_node_name?: string | null
  payload?: Record<string, unknown> | null
  occurred_at?: string
  client_event_id?: string
}

export interface ProcessEventOut {
  event_type: ProcessEventType
  client_event_id: string
  occurred_at: string
  source_type: ProcessSourceType
  source_id?: string | null
  course_id?: number | null
  kg_id?: number | null
  kg_node_uid?: string | null
  kg_node_name?: string | null
  payload?: Record<string, unknown> | null
}

export function newClientEventId(): string {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return crypto.randomUUID()
    }
  } catch {
    /* 回退 */
  }
  return `evt-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`
}

export function buildProcessEvent(input: ProcessEventInput): ProcessEventOut {
  return {
    event_type: input.event_type,
    client_event_id: input.client_event_id || newClientEventId(),
    occurred_at: input.occurred_at || new Date().toISOString(),
    source_type: input.source_type,
    source_id: input.source_id == null ? null : String(input.source_id),
    course_id: input.course_id ?? null,
    kg_id: input.kg_id ?? null,
    kg_node_uid: input.kg_node_uid ?? null,
    kg_node_name: input.kg_node_name ?? null,
    payload: input.payload ?? null,
  }
}

export async function postProcessEvents(events: ProcessEventOut[]): Promise<{
  accepted: number
  ignored: number
  rejected: number
} | null> {
  if (!isProcessRecordingEnabled()) return null
  if (!events.length) return null
  try {
    const account = accountSnapshot()
    const token = account.token
    const response = await fetch('/api/learning/process-events', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ events: events.slice(0, 50) }),
      keepalive: true,
    })
    if (!response?.ok) return null
    const data = await response.json()
    if (!isCurrentAccount(account)) return null
    return data
  } catch {
    return null
  }
}

/** 单条上报：等待本人偏好就绪后发送；关闭/切号/失败安静丢弃，不重试。 */
export function emitProcessEvent(input: ProcessEventInput) {
  const account = accountSnapshot()
  whenProcessRecordingReady(() => {
    if (!isProcessRecordingEnabled() || !isCurrentAccount(account)) return
    try {
      const event = buildProcessEvent(input)
      void postProcessEvents([event])
    } catch {
      /* 安静丢弃 */
    }
  })
}

export interface MisconceptionCandidate {
  rule_id: string
  method: string
  kg_node_uid?: string | null
  kg_node_name?: string | null
  title: string
  kind: 'simulate' | 'misconception'
  guess: string
  wrong_behavior: string
  observable: string
  support: string
  refutation: string
  probe: string
  source: string
  basis?: Record<string, unknown>
}

export interface MisconceptionMatchResult {
  status: 'candidates' | 'none'
  message: string
  candidates: MisconceptionCandidate[]
}

export async function matchMisconception(params: {
  method?: string | null
  kg_node_uid?: string | null
  kg_node_name?: string | null
  observation?: unknown
}): Promise<MisconceptionMatchResult> {
  const token = typeof localStorage === 'undefined' ? null : localStorage.getItem('token')
  const response = await fetch('/api/learning/misconception/match', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(params),
  })
  if (!response.ok) throw new Error('错误做法候选读取失败')
  return response.json()
}

export async function submitMisconceptionFeedback(params: {
  course_id?: number | null
  kg_id?: number | null
  kg_node_uid?: string | null
  kg_node_name?: string | null
  method?: string | null
  rule_ids: string[]
  choice: 'confirmed' | 'rejected' | 'other'
  own_words?: string | null
}): Promise<{ recorded: boolean; message: string; own_words_saved?: boolean }> {
  if (!isProcessRecordingEnabled()) {
    return { recorded: false, message: '学习过程记录已关闭，反馈未保存。' }
  }
  const token = typeof localStorage === 'undefined' ? null : localStorage.getItem('token')
  const response = await fetch('/api/learning/misconception/feedback', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(params),
  })
  if (!response.ok) {
    const detail = await response.json().catch(() => null)
    throw new Error(detail?.detail || '反馈提交失败')
  }
  return response.json()
}
