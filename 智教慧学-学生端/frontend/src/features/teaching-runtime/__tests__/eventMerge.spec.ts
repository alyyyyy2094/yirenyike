import { describe, expect, it } from 'vitest'
import type { RuntimeEvent } from '@/api/teachingRuntime'
import { applyRuntimeEvent, createTimeline, timelineIsTerminal } from '../eventMerge'

function event(seq: number, type: string, data: Record<string, unknown> = {}): RuntimeEvent {
  return {
    protocol_version: 'teaching-runtime/1.0.0',
    conversation_id: 'course:101:10',
    turn_id: 'turn-1',
    execution_id: 'exec-1',
    seq,
    type,
    created_at: '2026-11-20T00:00:00Z',
    data,
    id: `evt-${seq}`,
  }
}

describe('teaching runtime event merge', () => {
  it('deduplicates by id and seq and appends text only once', () => {
    const timeline = createTimeline()
    applyRuntimeEvent(timeline, event(1, 'turn_started'))
    applyRuntimeEvent(timeline, event(2, 'text_delta', { text: '先看' }))
    applyRuntimeEvent(timeline, event(2, 'text_delta', { text: '先看' }))
    applyRuntimeEvent(timeline, event(3, 'text_delta', { text: '队列。' }))
    expect(timeline.text).toBe('先看队列。')
    expect(timeline.events).toHaveLength(3)
    expect(timeline.lastSeq).toBe(3)
  })

  it('keeps validated artifacts and marks them stale', () => {
    const timeline = createTimeline()
    applyRuntimeEvent(timeline, event(1, 'artifact_validated', {
      artifact_id: 'a1', type: 'find_reference', status: 'validated',
      data: { sources: [] },
    }))
    expect(timeline.artifacts[0].status).toBe('validated')
    applyRuntimeEvent(timeline, event(2, 'artifact_stale', { artifact_id: 'a1' }))
    expect(timeline.artifacts[0].status).toBe('stale')
  })

  it('opens wait, consumes wait and reaches terminal state', () => {
    const timeline = createTimeline()
    applyRuntimeEvent(timeline, event(1, 'wait', {
      wait_id: 'w1', kind: 'clarification', prompt: '补充检索词',
    }))
    expect(timeline.status).toBe('waiting')
    expect(timeline.wait?.status).toBe('open')
    expect(timelineIsTerminal(timeline)).toBe(true)
    applyRuntimeEvent(timeline, event(2, 'wait_consumed', { wait_id: 'w1' }))
    expect(timeline.wait?.status).toBe('consumed')
    applyRuntimeEvent(timeline, event(3, 'turn_finished', { status: 'finished' }))
    expect(timeline.status).toBe('finished')
  })

  it('keeps an error event without pretending success', () => {
    const timeline = createTimeline()
    applyRuntimeEvent(timeline, event(1, 'error', { code: 'CURSOR_EXPIRED', message: '重同步' }))
    expect(timeline.error?.code).toBe('CURSOR_EXPIRED')
  })

  it('expires an open wait when the turn is cancelled', () => {
    const timeline = createTimeline()
    applyRuntimeEvent(timeline, event(1, 'wait', { wait_id: 'w2', kind: 'clarification' }))
    applyRuntimeEvent(timeline, event(2, 'cancel_requested', { generation: 1 }))
    expect(timeline.wait?.status).toBe('expired')
    applyRuntimeEvent(timeline, event(3, 'turn_finished', { status: 'cancelled' }))
    expect(timeline.status).toBe('cancelled')
  })

  it('tracks formal effect applied and failed without faking success', () => {
    const timeline = createTimeline()
    applyRuntimeEvent(timeline, event(1, 'formal_effect_applied', {
      effect_id: 'e1', action: 'start', target_ref: 'goal:g1:1',
    }))
    expect(timeline.formalEffect).toMatchObject({ effect_id: 'e1', action: 'start', status: 'applied' })
    applyRuntimeEvent(timeline, event(2, 'formal_effect_failed', {
      effect_id: 'e2', action: 'end', error_code: 'BUSINESS_COMMAND_FAILED',
    }))
    expect(timeline.formalEffect?.status).toBe('failed')
    expect(timeline.status).toBe('failed')
    expect(timeline.error?.code).toBe('BUSINESS_COMMAND_FAILED')
  })

  it('tracks strategy, hypotheses, experts and budget', () => {
    const timeline = createTimeline()
    applyRuntimeEvent(timeline, event(1, 'strategy_selected', { intent: 'predict', rationale: '先预测' }))
    applyRuntimeEvent(timeline, event(2, 'hypothesis_updated', {
      hypothesis_id: 'h1', status: 'testing', claim: '访问标记混用',
    }))
    applyRuntimeEvent(timeline, event(3, 'hypothesis_updated', {
      hypothesis_id: 'h1', status: 'stale',
    }))
    applyRuntimeEvent(timeline, event(4, 'expert_started', {
      expert_call_id: 'e1', role: 'diagnosis', purpose: 'explain_recent_error',
    }))
    applyRuntimeEvent(timeline, event(5, 'expert_finished', { expert_call_id: 'e1' }))
    applyRuntimeEvent(timeline, event(6, 'budget_updated', {
      model_calls: 2, expert_calls: 1, tool_calls: 3, steps: 4,
    }))
    expect(timeline.strategy).toBe('predict')
    expect(timeline.hypotheses).toHaveLength(1)
    expect(timeline.hypotheses[0].status).toBe('stale')
    expect(timeline.expertCalls[0].status).toBe('completed')
    expect(timeline.budget.expert_calls).toBe(1)
  })
})
