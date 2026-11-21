import type { RuntimeArtifact, RuntimeEvent, RuntimeWait } from '@/api/teachingRuntime'
export interface RuntimeTimeline {
  events: RuntimeEvent[]
  seen: Set<string>
  lastSeq: number
  text: string
  status: string
  wait: RuntimeWait | null
  artifacts: RuntimeArtifact[]
  error: Record<string, unknown> | null
  executionId: string | null
  strategy: string
  hypotheses: Array<Record<string, unknown>>
  budget: Record<string, number | null>
  expertCalls: Array<Record<string, unknown>>
  formalEffect: Record<string, unknown> | null
}

export function createTimeline(): RuntimeTimeline {
  return {
    events: [],
    seen: new Set<string>(),
    lastSeq: 0,
    text: '',
    status: 'accepted',
    wait: null,
    artifacts: [],
    error: null,
    executionId: null,
    strategy: '',
    hypotheses: [],
    budget: {},
    expertCalls: [],
    formalEffect: null,
  }
}

function upsertArtifact(list: RuntimeArtifact[], artifact: RuntimeArtifact, status?: string): RuntimeArtifact[] {
  const next = [...list]
  const index = next.findIndex((item) => item.artifact_id === artifact.artifact_id)
  const merged = { ...artifact, ...(status ? { status } : {}) } as RuntimeArtifact
  if (index >= 0) next[index] = { ...next[index], ...merged }
  else next.push(merged)
  return next
}

/** 按事件 ID/seq 去重并归并；服务器快照仍由页面单独读取作为权威。 */
export function applyRuntimeEvent(timeline: RuntimeTimeline, event: RuntimeEvent): RuntimeTimeline {
  const id = String(event.id || `${event.turn_id}:${event.seq}`)
  if (timeline.seen.has(id) || (event.seq > 0 && event.seq <= timeline.lastSeq)) return timeline
  timeline.seen.add(id)
  timeline.lastSeq = Math.max(timeline.lastSeq, Number(event.seq) || 0)
  timeline.events = [...timeline.events, event]
  if (event.execution_id) timeline.executionId = event.execution_id
  const data = event.data || {}
  switch (event.type) {
    case 'turn_started':
      timeline.status = 'running'
      break
    case 'text_delta':
      if (typeof data.text === 'string') timeline.text += data.text
      break
    case 'wait':
      timeline.status = 'waiting'
      timeline.wait = {
        wait_id: String(data.wait_id || ''),
        kind: String(data.kind || 'clarification') as RuntimeWait['kind'],
        status: 'open',
        prompt: String(data.prompt || ''),
        binding: (data.binding as Record<string, unknown>) || {},
        expires_at: null,
        consumed_by_turn: null,
      }
      break
    case 'wait_consumed':
      if (timeline.wait) timeline.wait = { ...timeline.wait, status: 'consumed' }
      break
    case 'artifact_draft':
    case 'artifact_validated':
    case 'artifact_submitted':
      if (data.artifact_id) {
        const artifact: RuntimeArtifact = {
          artifact_id: String(data.artifact_id),
          type: String(data.type || 'artifact'),
          version: '1.0.0',
          status: event.type === 'artifact_draft' ? 'draft'
            : event.type === 'artifact_submitted' ? 'submitted' : 'validated',
          source_refs: [],
          dependency_refs: [],
          data: (data.data as Record<string, unknown>) || {},
        }
        timeline.artifacts = upsertArtifact(timeline.artifacts, artifact)
      }
      break
    case 'artifact_stale':
      if (data.artifact_id) {
        timeline.artifacts = timeline.artifacts.map((item) => item.artifact_id === data.artifact_id
          ? { ...item, status: 'stale' } : item)
      }
      break
    case 'strategy_selected':
      if (typeof data.intent === 'string') timeline.strategy = data.intent
      break
    case 'hypothesis_updated':
      if (typeof data.hypothesis_id === 'string') {
        const index = timeline.hypotheses.findIndex((item) => item.id === data.hypothesis_id)
        const next = {
          id: data.hypothesis_id,
          ...(index >= 0 ? timeline.hypotheses[index] : {}),
          ...data,
        }
        timeline.hypotheses = index >= 0
          ? timeline.hypotheses.map((item, i) => (i === index ? next : item))
          : [...timeline.hypotheses, next]
      }
      break
    case 'expert_started':
      timeline.expertCalls = [...timeline.expertCalls, {
        expert_call_id: String(data.expert_call_id || ''),
        role: String(data.role || ''),
        purpose: String(data.purpose || ''),
        status: 'running',
      }]
      break
    case 'expert_finished':
    case 'expert_error':
      if (data.expert_call_id) {
        const status = event.type === 'expert_finished' ? 'completed' : 'failed'
        timeline.expertCalls = timeline.expertCalls.map((item) => item.expert_call_id === data.expert_call_id
          ? { ...item, status, error_code: data.error_code ?? null } : item)
      }
      break
    case 'budget_updated':
      timeline.budget = { ...(data as Record<string, number | null>) }
      break
    case 'formal_effect_applied':
    case 'formal_effect_failed':
      timeline.formalEffect = {
        ...data,
        status: event.type === 'formal_effect_applied' ? 'applied' : 'failed',
      }
      if (event.type === 'formal_effect_failed') {
        timeline.status = 'failed'
        timeline.error = {
          code: data.error_code || 'BUSINESS_COMMAND_FAILED',
          message: data.error_code || '正式命令未执行',
        }
      }
      break
    case 'error':
      timeline.error = { ...(data as Record<string, unknown>) }
      break
    case 'turn_finished':
      timeline.status = String(data.status || 'finished')
      if (['finished', 'failed', 'cancelled'].includes(timeline.status) && timeline.wait?.status === 'open') {
        timeline.wait = { ...timeline.wait, status: 'expired' }
      }
      break
    case 'cancel_requested':
      if (timeline.wait?.status === 'open') timeline.wait = { ...timeline.wait, status: 'expired' }
      break
    default:
      break
  }
  return timeline
}

export function timelineIsTerminal(timeline: RuntimeTimeline): boolean {
  return ['waiting', 'finished', 'failed', 'cancelled'].includes(timeline.status)
}
