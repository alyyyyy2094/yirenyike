import { ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RuntimeApiError, type RuntimeEvent, type RuntimeTurnSnapshot } from '@/api/teachingRuntime'
import { createLiveReply } from '../runtimeLive'

const transport = vi.hoisted(() => ({
  api: { snapshot: vi.fn() },
  stream: vi.fn(),
}))

vi.mock('../runtimeTransport', () => ({
  useRuntimeTransport: () => transport,
}))

import { useRuntimeTurns } from '../useRuntimeTurns'

function snapshot(status: RuntimeTurnSnapshot['status'], eventFloor: number): RuntimeTurnSnapshot {
  return {
    conversation_id: 'chat-1', turn_id: 'turn-1', course_id: 1, status,
    revision: 1, generation: 1, execution_id: 'exec-1', wait: null, artifacts: [],
    last_event_seq: 20, event_floor: eventFloor, error: null, result: null,
    created_at: null, updated_at: null,
  } as unknown as RuntimeTurnSnapshot
}

function textEvent(seq: number): RuntimeEvent {
  return {
    protocol_version: '1.0.0', conversation_id: 'chat-1', turn_id: 'turn-1',
    execution_id: 'exec-1', seq, type: 'text_preview', created_at: null,
    data: { text: '正在恢复。' }, id: `event-${seq}`,
  }
}

function waitEvent(seq: number): RuntimeEvent {
  return {
    protocol_version: '1.0.0', conversation_id: 'chat-1', turn_id: 'turn-1',
    execution_id: 'exec-1', seq, type: 'wait', created_at: null,
    data: { kind: 'learner_answer', prompt: '请再想一想。' }, id: `event-${seq}`,
  }
}

function hook() {
  return useRuntimeTurns({
    task: () => null, scopeVersion: () => 0, busy: () => false,
    log: ref(null), error: ref(''), capabilityState: ref({}), lastStrategy: ref(''),
  })
}

function viewEvent(type: string, artifactId: string, seq: number): RuntimeEvent {
  return {
    protocol_version: '1.0.0', conversation_id: 'chat-1', turn_id: 'turn-1',
    execution_id: 'exec-1', seq, type, created_at: null,
    data: type === 'lesson_view_retracted'
      ? { artifact_id: artifactId }
      : { visual: { kind: 'partition', artifact_id: artifactId, frames: [{ id: 'p0' }] }, provisional: true },
    id: `event-${seq}`,
  }
}

describe('运行中回合的游标恢复', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('provisional 视图只有已提交文本或终态到达后才展示，不按固定延时闪现', async () => {
    vi.useFakeTimers()
    const runtime = hook()
    runtime.liveReply.value = createLiveReply()
    runtime.updateProgress(viewEvent('lesson_view_ready', 'a1', 1))
    expect(runtime.liveReply.value?.views).toHaveLength(0)
    expect(runtime.liveReply.value?.pendingViews).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(500)
    expect(runtime.liveReply.value?.views).toHaveLength(0)
    runtime.updateProgress(textEvent(2))
    expect(runtime.liveReply.value?.views).toHaveLength(1)
    expect(runtime.liveReply.value?.pendingViews).toHaveLength(0)
  })

  it('等待在任意长延时后到达也不会闪现 provisional 视图', async () => {
    vi.useFakeTimers()
    const runtime = hook()
    runtime.liveReply.value = createLiveReply()
    runtime.updateProgress(viewEvent('lesson_view_ready', 'a1', 1))
    await vi.advanceTimersByTimeAsync(500)
    runtime.updateProgress(waitEvent(2))
    expect(runtime.liveReply.value?.views).toHaveLength(0)
    expect(runtime.liveReply.value?.pendingViews).toHaveLength(0)
  })

  it('缓冲期内收到 retract 时不展示视图', async () => {
    vi.useFakeTimers()
    const runtime = hook()
    runtime.liveReply.value = createLiveReply()
    runtime.updateProgress(viewEvent('lesson_view_ready', 'a1', 1))
    runtime.updateProgress(viewEvent('lesson_view_retracted', 'a1', 2))
    await vi.advanceTimersByTimeAsync(200)
    expect(runtime.liveReply.value?.views).toHaveLength(0)
    expect(runtime.liveReply.value?.pendingViews).toHaveLength(0)
  })

  it('CURSOR_EXPIRED 后重新读快照并从新的 event_floor 续流', async () => {
    const runtime = hook()
    let calls = 0
    let notice = ''
    transport.api.snapshot
      .mockResolvedValueOnce(snapshot('running', 7))
      .mockResolvedValueOnce(snapshot('running', 9))
      .mockResolvedValueOnce(snapshot('finished', 9))
    transport.stream.mockImplementation(async (_turnId: string, afterSeq: number, onEvent: (event: RuntimeEvent) => void) => {
      calls += 1
      if (calls === 1) throw new RuntimeApiError('事件游标已过期', 409, 'CURSOR_EXPIRED')
      notice = runtime.liveReply.value?.notice || ''
      expect(afterSeq).toBe(9)
      onEvent(textEvent(10))
    })

    const settled = await runtime.waitForTurn('turn-1', 0)
    expect(settled.status).toBe('finished')
    expect(transport.stream).toHaveBeenCalledTimes(2)
    expect(transport.stream.mock.calls[1][1]).toBe(9)
    expect(notice).toContain('快照恢复')
  })
})
