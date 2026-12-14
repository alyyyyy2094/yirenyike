import { describe, expect, it } from 'vitest'
import type { RuntimeEvent } from '@/api/teachingRuntime'
import { applyLiveEvent, createLiveReply } from '../runtimeLive'

function event(type: string, data: Record<string, unknown>, seq = 1): RuntimeEvent {
  return {
    protocol_version: '1.0.0', conversation_id: 'chat-1', turn_id: 'turn-1',
    execution_id: 'exec-1', seq, type, created_at: null, data, id: `event-${seq}`,
  }
}

describe('流式气泡事件合并', () => {
  it('文本预览整体替换，不回退已就绪视图', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('text_preview', { text: '先看数组。' }))
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: { kind: 'partition', artifact_id: 'artifact-1', frames: [{ id: 'p0' }] },
    }, 2))
    applyLiveEvent(live, event('text_delta', { text: '先看数组。\n\n继续。' }, 3))
    expect(live.text).toContain('继续')
    expect(live.view?.kind).toBe('partition')
    expect(live.view?.scene.artifact_id).toBe('artifact-1')
  })

  it('只接受四类已校验视图，知识视图和缺帧事件忽略', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: { kind: 'knowledge', artifact_id: 'a', frames: [1] },
    }))
    expect(live.view).toBeUndefined()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: { kind: 'path', artifact_id: 'a', frames: [] },
    }, 2))
    expect(live.view).toBeUndefined()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: { kind: 'path', frames: [{ id: 'p0' }] },
    }, 3))
    expect(live.view).toBeUndefined()
  })

  it('provisional 视图在 learner_answer 等待前被撤回', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: { kind: 'partition', artifact_id: 'a1', frames: [{ id: 'p0' }] },
      provisional: true,
    }))
    expect(live.view?.provisional).toBe(true)
    applyLiveEvent(live, event('lesson_view_retracted', { artifact_id: 'a1' }, 2))
    expect(live.view).toBeUndefined()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: { kind: 'partition', artifact_id: 'a1', frames: [{ id: 'p0' }] },
      provisional: false,
    }, 3))
    expect(live.view?.provisional).toBe(false)
  })

  it('新回合开始清空文本、活动和视图', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('text_preview', { text: '旧回合' }))
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: { kind: 'quicksort', artifact_id: 'a', frames: [{ id: 'q0' }] },
    }, 2))
    applyLiveEvent(live, event('turn_started', {}, 3))
    expect(live.text).toBe('')
    expect(live.view).toBeUndefined()
    expect(live.steps).toEqual([])
  })
})
