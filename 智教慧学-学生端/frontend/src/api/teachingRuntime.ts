import { isAxiosError } from 'axios'
import request from '@/utils/request'
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'
import type { RuntimeRollout as GeneratedRuntimeRollout } from '@/types/api-generated'
import { readSSE } from './sse'

export type RuntimeTurnStatus = 'accepted' | 'running' | 'waiting' | 'finished' | 'failed' | 'cancelled'
export type RuntimeWaitKind = 'learner_answer' | 'clarification' | 'approval'
export type RuntimeWaitStatus = 'open' | 'consumed' | 'expired'

export interface RuntimeMaterial {
  name: string
  text: string
  kind: 'text' | 'csv' | 'image_ocr' | 'pdf_ocr'
}

export interface RuntimeCommand {
  kind: 'auto' | 'note' | 'formal' | 'read_learning_evidence' | 'read_visible_source'
    | 'find_reference' | 'find_exercise' | 'simulate_example' | 'compare_trace'
    | 'list_resumable_runs' | 'skill_practice' | 'edit_example' | 'practice_example'
  arguments: Record<string, unknown>
}

export interface RuntimeWaitOption {
  id: string
  label: string
  description: string
  recommended: boolean
}

export interface RuntimeWait {
  wait_id: string
  kind: RuntimeWaitKind
  status: RuntimeWaitStatus
  prompt: string
  binding: Record<string, unknown>
  expires_at: string | null
  consumed_by_turn: string | null
  options?: RuntimeWaitOption[]
  allow_free_text?: boolean
  free_text_label?: string
}

export interface RuntimeArtifact {
  artifact_id: string
  type: string
  version: string
  status: 'draft' | 'validated' | 'submitted' | 'stale'
  source_refs: string[]
  dependency_refs: string[]
  data: Record<string, unknown>
}

export interface RuntimeTaskBinding {
  run_id?: string
  section_uid?: string | null
  goal?: string
  status?: string
  reading_focus?: RuntimeReadingFocus & { label: string }
}

export interface RuntimeReadingFocus {
  activity_id: string
  focus_id: string
}

export interface RuntimeVisualFocus {
  base_turn_id?: string
  artifact_id?: string
  frame_id?: string
  entity_ids?: string[]
  graph_name?: string
  node_id?: string
  node_name?: string
}

export interface RuntimeTurnSnapshot {
  conversation_id: string
  turn_id: string
  course_id: number
  status: RuntimeTurnStatus
  revision: number
  generation: number
  execution_id: string | null
  wait: RuntimeWait | null
  artifacts: RuntimeArtifact[]
  last_event_seq: number
  event_floor: number
  error: Record<string, unknown> | null
  result: Record<string, unknown> | null
  capability?: string
  capability_state?: Record<string, unknown>
  cancel_requested: boolean
  created_at: string | null
  updated_at: string | null
  teaching_state_version: number
  strategy: string | null
  hypotheses: Array<Record<string, unknown>>
  budget: Record<string, number | null>
  expert_calls: Array<Record<string, unknown>>
  task_context?: RuntimeTaskBinding
}

export interface RuntimeVisualGenerationRequest {
  mode: 'auto' | 'explicit' | 'manual'
  request_id?: string
  selected_text?: string
  anchor_quote?: string
}

export interface RuntimeVisualStep {
  title: string
  detail: string
  state?: string[]
  branch?: string
  substeps?: Array<{ detail: string; state?: string[] }>
}

export interface RuntimeVisualFallback {
  title: string
  steps: RuntimeVisualStep[]
  message: string
}

export interface RuntimeVisualGenerationResult {
  status: 'generated' | 'skipped' | 'failed'
  reason?: string | null
  snapshot?: RuntimeTurnSnapshot | null
  fallback?: RuntimeVisualFallback | null
}

export interface RuntimeHypothesis {
  id: string
  claim: string
  status: string
  confidence?: string
  supporting_evidence_ids?: string[]
  contradicting_evidence_ids?: string[]
}

export interface RuntimeConstraint {
  id: string
  text: string
  source?: string
  active?: boolean
}

export interface RuntimeTeachingState {
  schema_version: string
  version: number
  run_id?: string | null
  section_uid?: string | null
  goal: Record<string, unknown>
  constraints: RuntimeConstraint[]
  evidence: Array<Record<string, unknown>>
  hypotheses: RuntimeHypothesis[]
  strategy: Record<string, unknown>
  artifacts: Array<Record<string, unknown>>
  budget: Record<string, number | null>
}

export interface RuntimeTurnAccepted {
  conversation_id: string
  turn_id: string
  status: RuntimeTurnStatus
  capability?: string
  revision: number
  last_event_seq: number
  idempotent: boolean
}

export interface RuntimeWaitResumed {
  conversation_id: string
  turn_id: string
  previous_turn_id: string
  wait_id: string
  status: RuntimeTurnStatus
  capability?: string
  revision: number
  idempotent: boolean
}

export interface RuntimeCancelResult {
  turn_id: string
  execution_id: string | null
  status: RuntimeTurnStatus
  generation: number
  cancel_requested: boolean
}

export interface RuntimeEffect {
  effect_id: string
  action: string
  status: 'reserved' | 'applied' | 'failed' | 'unknown'
  target_ref: string
  result: Record<string, unknown>
  error_code: string | null
  error_message: string | null
  created_at: string | null
  finished_at: string | null
}

export interface RuntimeExposure {
  source_kind: string
  source_id: string | null
  section_uid: string | null
  variant_signature: string
  created_at: string | null
}

export interface RuntimeActivityConstraints {
  run_id: string
  version: number
  scope: string
  status: string
  policy: Record<string, unknown>
  policy_source: 'frozen' | 'legacy' | 'catalog'
  required_checks: number
  expected_modes: string[]
  started_prefix: string[]
  frozen: boolean
}

// 由 backend OpenAPI 生成；见 backend/tools/export_openapi.py。
export type RuntimeRollout = GeneratedRuntimeRollout

export interface RuntimeTurnSummary {
  snapshot?: RuntimeTurnSnapshot | null
  conversation_id: string
  turn_id: string
  status: RuntimeTurnStatus
  kind: string
  message: string
  capability?: string
  revision: number
  created_at: string | null
  updated_at: string | null
  last_event_seq: number
  wait_id: string | null
}

export interface RuntimeEvent {
  protocol_version: string
  conversation_id: string
  turn_id: string
  execution_id: string | null
  seq: number
  type: string
  created_at: string | null
  data: Record<string, unknown>
  id: string
}

export interface RuntimeEventPage {
  conversation_id: string
  turn_id: string
  events: RuntimeEvent[]
  last_seq: number
  event_floor: number
  terminal: boolean
}

export interface RuntimeCapability {
  id: string
  label: string
  description: string
  answer_policy: string
  write_policy: string
  artifact_types: string[]
}

export interface RuntimeCapabilityList {
  default: string
  caps: RuntimeCapability[]
}

export interface RuntimeUsage {
  model_calls: number
  route_calls?: number
  tool_calls: number
  expert_calls: number
  prompt_tokens: number
  completion_tokens: number
  tokens: number
  cost_usd: number | null
  wall_ms: number
}

export interface RuntimeTraceEntry {
  stage: string
  label: string
  status: string
  duration_ms: number | null
  summary: string
  tool: string | null
  source_count: number
}

export class RuntimeApiError extends Error {
  status: number
  code: string

  constructor(message: string, status: number, code: string) {
    super(message)
    this.name = 'RuntimeApiError'
    this.status = status
    this.code = code
  }
}

const localEndpoint = '/learning/workspace/runtime'
export const agentArtsWorkspaceEndpoint = '/agentarts/workspace/runtime'

function responseError(status: number, payload: unknown): RuntimeApiError {
  const detail = payload && typeof payload === 'object' && 'detail' in payload ? payload.detail : payload
  let code = 'INTERNAL'
  let message = `请求失败（${status}）`
  if (typeof detail === 'string' && detail) message = detail
  else if (detail && typeof detail === 'object') {
    if ('code' in detail && typeof detail.code === 'string') code = detail.code
    if ('message' in detail && typeof detail.message === 'string') message = detail.message
  }
  return new RuntimeApiError(message, status, code)
}

export function runtimeHttpError(error: unknown): RuntimeApiError | null {
  if (error instanceof RuntimeApiError) return error
  if (isAxiosError(error) && error.response) return responseError(error.response.status, error.response.data)
  return null
}

async function detailError(response: Response): Promise<RuntimeApiError> {
  const payload: unknown = await response.json().catch(() => undefined)
  return responseError(response.status, payload)
}

export interface RuntimeConversation {
  id: string
  course_id: number
  title: string
  revision: number
  archived_at: string | null
  created_at: string
  updated_at: string
}

export function createTeachingRuntimeApi(endpoint = localEndpoint) {
  return {
    conversations: (courseId: number, query = '', includeArchived = false, offset = 0) =>
      request.get<RuntimeConversation[]>(`${endpoint}/conversations`, {
        params: { course_id: courseId, query, include_archived: includeArchived, limit: 30, offset },
      }),

    createConversation: (courseId: number) =>
      request.post<RuntimeConversation>(`${endpoint}/conversations`, { course_id: courseId }),

    conversation: (id: string) =>
      request.get<RuntimeConversation>(`${endpoint}/conversations/${encodeURIComponent(id)}`),

    updateConversation: (id: string, body: { title?: string; archived?: boolean }) =>
      request.patch<RuntimeConversation>(`${endpoint}/conversations/${encodeURIComponent(id)}`, body),

    accept: (body: {
      course_id: number
      conversation_id?: string
      request_id: string
      message?: string
      material?: RuntimeMaterial
      capability?: string
      visual_spec?: Record<string, unknown> | null
      example_id?: string | null
      command?: RuntimeCommand
      run_id?: string | null
      section_uid?: string | null
      reading_focus?: RuntimeReadingFocus
      visual_focus?: RuntimeVisualFocus
      expected_revision?: number
      expected_teaching_version?: number
    }) => request.post<RuntimeTurnAccepted>(`${endpoint}/turns`, body, { timeout: 20000 }),

    list: (courseId: number, limit = 20, conversationId?: string, beforeRevision?: number) =>
      request.get<RuntimeTurnSummary[]>(`${endpoint}/turns`, {
        params: { course_id: courseId, limit, conversation_id: conversationId, before_revision: beforeRevision },
      }),

    state: (courseId: number) =>
      request.get<RuntimeTeachingState>(`${endpoint}/teaching-state`, { params: { course_id: courseId } }),

    rollout: (courseId: number) =>
      request.get<RuntimeRollout>(`${endpoint}/rollout`, { params: { course_id: courseId } }),

    capabilities: () =>
      request.get<RuntimeCapabilityList>(`${endpoint}/capabilities`),

    trace: (turnId: string) =>
      request.get<import('@/types/api-generated').ExecutionTrace>(`${endpoint}/turns/${encodeURIComponent(turnId)}/trace`),

    snapshot: (turnId: string) =>
      request.get<RuntimeTurnSnapshot>(`${endpoint}/turns/${encodeURIComponent(turnId)}`),

    generateVisual: (turnId: string, body: RuntimeVisualGenerationRequest) =>
      request.post<RuntimeVisualGenerationResult>(
        `${endpoint}/turns/${encodeURIComponent(turnId)}/visuals`, body, { timeout: 70000 }),

    events: (turnId: string, afterSeq = 0) =>
      request.get<RuntimeEventPage>(`${endpoint}/turns/${encodeURIComponent(turnId)}/events`, {
        params: { after_seq: afterSeq, follow: false },
      }),

    resume: (waitId: string, body: {
      request_id: string
      answer?: string
      selected_option?: string
      answer_kind?: 'text' | 'prediction' | 'condition_correction' | 'choice'
      structured_answer?: Record<string, unknown>
      expected_revision?: number
      approval?: boolean
    }) => request.post<RuntimeWaitResumed>(
      `${endpoint}/waits/${encodeURIComponent(waitId)}/resume`, body, { timeout: 20000 }),

    effect: (effectId: string) =>
      request.get<RuntimeEffect>(`${endpoint}/effects/${encodeURIComponent(effectId)}`),

    exposures: (courseId: number, limit = 50) =>
      request.get<RuntimeExposure[]>(`${endpoint}/exposures`, { params: { course_id: courseId, limit } }),

    activityConstraints: (runId: string) =>
      request.get<RuntimeActivityConstraints>(`${endpoint}/activity-constraints`, { params: { run_id: runId } }),

    cancel: (executionId: string, body: { request_id: string; expected_generation?: number }) =>
      request.post<RuntimeCancelResult>(
        `${endpoint}/executions/${encodeURIComponent(executionId)}/cancel`, body, { timeout: 20000 }),

    remove: (turnId: string) =>
      request.delete<{ deleted: boolean; turn_id: string }>(
        `${endpoint}/turns/${encodeURIComponent(turnId)}`),
  }
}

export const teachingRuntimeApi = createTeachingRuntimeApi()

/**
 * 用 fetch 读取 SSE；不能把令牌放 URL。返回的 Promise 在流结束、主动 abort
 * 或账号切换时 resolve；HTTP 错误抛 RuntimeApiError（含 CURSOR_EXPIRED）。
 */
export async function streamRuntimeEvents(
  turnId: string,
  afterSeq: number,
  onEvent: (event: RuntimeEvent) => void,
  signal?: AbortSignal,
  endpoint = localEndpoint,
): Promise<void> {
  const snapshot = accountSnapshot()
  const headers: Record<string, string> = { Accept: 'text/event-stream' }
  if (snapshot.token) headers.Authorization = `Bearer ${snapshot.token}`
  const response = await fetch(
    `/api${endpoint}/turns/${encodeURIComponent(turnId)}/events?after_seq=${afterSeq}&follow=true`,
    { headers, cache: 'no-store', signal },
  )
  if (!response.ok) throw await detailError(response)
  if (!response.body) return

  const result = await readSSE(
    response,
    { blockMode: true, shouldContinue: () => isCurrentAccount(snapshot) },
    (data) => {
      try {
        const event = JSON.parse(data) as RuntimeEvent
        if (event && typeof event.type === 'string') onEvent(event)
      } catch {
        // 忽略无法解析的保活/框架行。
      }
    },
  )
  if (result === 'stopped' && !isCurrentAccount(snapshot)) {
    throw new RuntimeApiError('账号已切换，已停止当前事件流。', 401, 'AUTH_REQUIRED')
  }
}

export function runtimeRequestId(prefix = 'runtime'): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}-${crypto.randomUUID()}`
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`
}
