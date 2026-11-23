import { describe, expect, it } from 'vitest'
import type { RuntimeTurnSnapshot } from '@/api/teachingRuntime'
import {
  extractRuntimeReply, formalCommandForAction, isEchoedAnswer, runtimeChatCommand, runtimeStatusLabel,
  runtimeSubmitAnswer,
} from '../runtimeChat'

function snapshot(overrides: Partial<RuntimeTurnSnapshot> = {}): RuntimeTurnSnapshot {
  return {
    conversation_id: 'course:1:1',
    turn_id: 'turn-1',
    course_id: 1,
    status: 'finished',
    revision: 1,
    generation: 0,
    execution_id: 'exec-1',
    wait: null,
    artifacts: [],
    last_event_seq: 1,
    event_floor: 0,
    error: null,
    result: null,
    cancel_requested: false,
    created_at: null,
    updated_at: null,
    teaching_state_version: 0,
    strategy: null,
    hypotheses: [],
    budget: {},
    expert_calls: [],
    ...overrides,
  }
}

describe('runtime chat adapter', () => {
  it('builds note and auto commands', () => {
    expect(runtimeChatCommand('note', 'hi')).toEqual({ kind: 'note', arguments: { text: 'hi' } })
    expect(runtimeChatCommand('auto', 'hi')).toEqual({ kind: 'auto', arguments: {} })
  })

  it('prefers result text and falls back to artifact text', () => {
    expect(extractRuntimeReply(snapshot({ result: { text: '答案' } })).text).toBe('答案')
    expect(extractRuntimeReply(snapshot({
      artifacts: [{
        artifact_id: 'a1', type: 'note', version: '1.0.0', status: 'validated',
        source_refs: [], dependency_refs: [], data: { reply: '来自产物' },
      }],
    })).text).toBe('来自产物')
  })

  it('extracts a compact tool result card from the artifact', () => {
    const reply = extractRuntimeReply(snapshot({
      artifacts: [{
        artifact_id: 'a2', type: 'read_visible_source', version: '1.0.0', status: 'validated',
        source_refs: [], dependency_refs: [], data: {
          section_name: '6.5 最短路径', title: '6.5 最短路径 · 教材', content: 'Dijkstra...',
        },
      }],
    }))
    expect(reply.tool).toEqual({
      type: 'read_visible_source',
      label: '可见教材',
      sectionName: '6.5 最短路径',
      title: '6.5 最短路径 · 教材',
      algorithm: undefined,
      stepCount: undefined,
      sourceCount: undefined,
      exerciseCount: undefined,
      runCount: undefined,
      status: undefined,
    })
    expect(JSON.stringify(reply.tool)).not.toContain('Dijkstra')
  })

  it('keeps shortest path graph and trace for drawing', () => {
    const reply = extractRuntimeReply(snapshot({
      artifacts: [{
        artifact_id: 'a3', type: 'simulate_example', version: '1.0.0', status: 'validated',
        source_refs: [], dependency_refs: [], data: {
          algorithm: 'shortest_path',
          graph: {
            nodes: ['A', 'B'], directed: false, start: 'A', target: 'B',
            edges: [{ source: 'A', target: 'B', weight: 2 }],
          },
          steps: [{ label: '第 1 轮：确定 A', selected: 'A', changed: [], distances: { A: 0, B: 2 }, predecessors: { A: null, B: 'A' } }],
        },
      }],
    }))
    expect(reply.tool?.algorithm).toBe('shortest_path')
    expect(reply.tool?.graph?.start).toBe('A')
    expect(reply.tool?.trace).toHaveLength(1)
  })

  it('keeps wait and error separate from answer text', () => {
    const waiting = extractRuntimeReply(snapshot({
      status: 'waiting',
      wait: {
        wait_id: 'wait-1', kind: 'clarification', status: 'open', prompt: '补充课程',
        binding: {}, expires_at: null, consumed_by_turn: null,
      },
    }))
    expect(waiting.waiting).toBe(true)
    expect(waiting.waitId).toBe('wait-1')
    expect(waiting.waitPrompt).toBe('补充课程')

    const failed = extractRuntimeReply(snapshot({
      status: 'failed',
      error: { code: 'INTERNAL', message: '执行失败' },
    }))
    expect(failed.error).toBe('执行失败')
  })

  it('detects a resumed turn that only echoes the student answer', () => {
    expect(isEchoedAnswer('随机，你定', '随机，你定')).toBe(true)
    expect(isEchoedAnswer('  随机，你定 ', '随机，你定')).toBe(true)
    expect(isEchoedAnswer('好的，我们用 A-B、A-C 做一个 BFS。', '随机，你定')).toBe(false)
    expect(isEchoedAnswer('', '随机，你定')).toBe(false)
  })

  it('labels statuses without inventing success', () => {
    expect(runtimeStatusLabel('waiting')).toBe('等待补充')
    expect(runtimeStatusLabel('failed')).toBe('失败')
  })

  it('builds formal attempt/run commands with the task version', () => {
    const context = {
      runId: 'run-1', goal: 'BFS', status: 'active', activityId: 'act-1',
      activityTitle: 'BFS', activityMode: 'practice', attemptId: 'attempt-1',
      sectionUid: 'section-1', runVersion: 7, attemptVersion: null,
    }
    expect(formalCommandForAction('help', context)).toEqual({
      kind: 'formal',
      arguments: { action: 'help', attempt_id: 'attempt-1', expected_version: 7 },
    })
    expect(formalCommandForAction('end', context)).toEqual({
      kind: 'formal',
      arguments: { action: 'end', run_id: 'run-1', expected_version: 7 },
    })
    expect(formalCommandForAction('replace', { ...context, attemptId: null })).toBeNull()
    expect(formalCommandForAction('retry_practice', {
      ...context, attemptId: null, lastAttemptId: 'attempt-0',
    })).toMatchObject({ arguments: { action: 'retry_practice', attempt_id: 'attempt-0' } })
  })

  it('builds submit commands with the answer and refuses empty or missing attempts', () => {
    const context = {
      runId: 'run-1', goal: 'BFS', status: 'active', activityId: 'act-1',
      activityTitle: 'BFS', activityMode: 'practice', attemptId: 'attempt-1',
      sectionUid: 'section-1', runVersion: 7, attemptVersion: null,
    }
    expect(formalCommandForAction('submit', context, 'A')).toEqual({
      kind: 'formal',
      arguments: { action: 'submit', attempt_id: 'attempt-1', expected_version: 7, answer: 'A' },
    })
    expect(formalCommandForAction('submit', context, '  B  ')).toMatchObject({
      arguments: { answer: 'B' },
    })
    expect(formalCommandForAction('submit', context, '')).toBeNull()
    expect(formalCommandForAction('submit', { ...context, attemptId: null }, 'A')).toBeNull()
  })

  it('formats submit answers like the old activity pane', () => {
    const base = {
      runId: 'run-1', goal: 'BFS', status: 'active', activityId: 'act-1',
      activityTitle: 'BFS', activityMode: 'practice', attemptId: 'attempt-1',
      sectionUid: 'section-1', runVersion: 7, attemptVersion: null,
    }
    expect(runtimeSubmitAnswer({ ...base, answerFormat: 'fields', answerFields: ['a', 'b'] }, {
      fields: { a: '0', b: '1' },
    })).toBe('0,1')
    expect(runtimeSubmitAnswer({ ...base, answerFormat: 'tree_order' }, { treeOrder: 'A,B,C' })).toBe('A,B,C')
    expect(runtimeSubmitAnswer({ ...base, answerOptions: [{ key: 'A', text: '栈' }] }, { choice: 'A' })).toBe('A')
    expect(runtimeSubmitAnswer(base, { text: ' 自由作答 ' })).toBe('自由作答')
  })

  it('surfaces formal effect status and unknown/failed errors', () => {
    const applied = extractRuntimeReply(snapshot({
      result: { formal_effect: { action: 'help', status: 'applied' } },
    }))
    expect(applied.text).toContain('help')
    expect(applied.text).toContain('applied')
    expect(applied.error).toBe('')

    const unknown = extractRuntimeReply(snapshot({
      result: { formal_effect: { action: 'end', status: 'unknown', error_code: 'EFFECT_UNKNOWN' } },
    }))
    expect(unknown.error).toContain('未知')
  })
})
