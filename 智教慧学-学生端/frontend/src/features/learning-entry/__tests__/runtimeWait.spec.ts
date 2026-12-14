import { ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { RuntimeApiError, type RuntimeEvent, type RuntimeTurnSnapshot } from '@/api/teachingRuntime'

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

function hook() {
  return useRuntimeTurns({
    task: () => null, scopeVersion: () => 0, busy: () => false,
    log: ref(null), error: ref(''), capabilityState: ref({}), lastStrategy: ref(''),
  })
}

describe('运行中回合的游标恢复', () => {
  beforeEach(() => {
    vi.clearAllMocks()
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
