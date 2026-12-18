import { describe, expect, it } from 'vitest'
import type { RuntimeEvent } from '@/api/teachingRuntime'
import {
  activeLiveViews, applyLiveEvent, createLiveReply, deferredLiveViews, flushPendingViews,
} from '../runtimeLive'

function event(type: string, data: Record<string, unknown>, seq = 1): RuntimeEvent {
  return {
    protocol_version: '1.0.0', conversation_id: 'chat-1', turn_id: 'turn-1',
    execution_id: 'exec-1', seq, type, created_at: null, data, id: `event-${seq}`,
  }
}

function view(artifactId: string, kind = 'partition') {
  return { kind, artifact_id: artifactId, frames: [{ id: 'p0' }] }
}

describe('流式气泡事件合并', () => {
  it('answer_basis 事件更新固定标签并在新回合清空', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('answer_basis_selected', {
      mode: 'unregistered_relation_general_knowledge', note: '',
    }))
    expect(live.answerBasis?.mode).toBe('unregistered_relation_general_knowledge')
    applyLiveEvent(live, event('answer_basis_selected', { mode: 'freeform' }, 2))
    expect(live.answerBasis?.mode).toBe('unregistered_relation_general_knowledge')
    applyLiveEvent(live, event('turn_started', {}, 3))
    expect(live.answerBasis).toBeUndefined()
  })

  it('文本预览整体替换，不影响已就绪视图', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('text_preview', { text: '先看数组。' }))
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: view('artifact-1'), provisional: false,
    }, 2))
    applyLiveEvent(live, event('text_delta', { text: '先看数组。\n\n继续。' }, 3))
    expect(live.text).toContain('继续')
    expect(live.views).toHaveLength(1)
    expect(live.views[0].scene.artifact_id).toBe('artifact-1')
  })

  it('provisional 先进入安全缓冲，flush 后才展示', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: view('a1'), provisional: true,
    }))
    expect(live.pendingViews).toHaveLength(1)
    expect(live.views).toHaveLength(0)
    flushPendingViews(live)
    expect(live.pendingViews).toHaveLength(0)
    expect(live.views).toHaveLength(1)
    expect(live.views[0].provisional).toBe(true)
  })

  it('等待撤回会清掉尚未 flush 的 provisional 和已展示视图', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: view('a1'), provisional: true,
    }))
    applyLiveEvent(live, event('lesson_view_retracted', { artifact_id: 'a1' }, 2))
    expect(live.pendingViews).toHaveLength(0)
    expect(live.views).toHaveLength(0)

    applyLiveEvent(live, event('lesson_view_ready', {
      visual: view('a2'), provisional: true,
    }, 3))
    flushPendingViews(live)
    applyLiveEvent(live, event('lesson_view_retracted', { artifact_id: 'a2' }, 4))
    expect(live.views).toHaveLength(0)
  })

  it('终态视图直接展示并替换同 artifact 的 provisional', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: view('a1'), provisional: true,
    }))
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: view('a1'), provisional: false,
    }, 2))
    expect(live.pendingViews).toHaveLength(0)
    expect(live.views).toHaveLength(1)
    expect(live.views[0].provisional).toBe(false)
  })

  it('保留全部视图，首屏只激活最近两个，其余延迟到终态展开', () => {
    const live = createLiveReply()
    for (const [index, id] of ['a1', 'a2', 'a3'].entries()) {
      applyLiveEvent(live, event('lesson_view_ready', {
        visual: view(id), provisional: true,
      }, index + 1))
    }
    flushPendingViews(live)
    expect(live.views).toHaveLength(3)
    expect(activeLiveViews(live).map(item => item.scene.artifact_id)).toEqual(['a2', 'a3'])
    expect(deferredLiveViews(live).map(item => item.scene.artifact_id)).toEqual(['a1'])
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: view('a2'), provisional: false,
    }, 4))
    expect(live.views).toHaveLength(3)
    expect(live.views[1].provisional).toBe(false)
  })

  it('已提交文本到达后才释放 provisional，等待先到则丢弃', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: view('a1'), provisional: true,
    }, 1))
    expect(live.views).toHaveLength(0)
    expect(live.pendingViews).toHaveLength(1)
    applyLiveEvent(live, event('wait', { kind: 'learner_answer', prompt: '?' }, 2))
    expect(live.views).toHaveLength(0)
    expect(live.pendingViews).toHaveLength(0)

    applyLiveEvent(live, event('lesson_view_ready', {
      visual: view('a2'), provisional: true,
    }, 3))
    applyLiveEvent(live, event('text_preview', { text: '先看这一步。' }, 4))
    expect(live.views.map(item => item.scene.artifact_id)).toEqual(['a2'])
    expect(live.pendingViews).toHaveLength(0)
  })

  it('终态事件携带 visuals/anchors 时全部接收并按文本位置排序', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: view('a1'),
      visuals: [view('a1'), view('a2', 'steps')],
      anchors: [
        { start: 4, end: 8, artifact_id: 'a1', frame_id: 'p0' },
        { start: 0, end: 4, artifact_id: 'a2' },
      ],
      provisional: false,
    }))
    expect(live.views.map(item => item.scene.artifact_id)).toEqual(['a1', 'a2'])
    expect(live.anchors.map(item => item.artifact_id)).toEqual(['a2', 'a1'])
  })

  it('steps 视图可进入流式气泡', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: { kind: 'steps', artifact_id: 's1', frames: [{ id: 's0', label: '比较', note: '' }] },
      provisional: false,
    }))
    expect(live.views).toHaveLength(1)
    expect(live.views[0].kind).toBe('steps')
  })

  it('只接受已知视图，知识视图和缺帧事件忽略', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: { kind: 'knowledge', artifact_id: 'a', frames: [1] },
    }))
    expect(live.views).toHaveLength(0)
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: { kind: 'path', artifact_id: 'a', frames: [] },
    }, 2))
    expect(live.views).toHaveLength(0)
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: { kind: 'path', frames: [{ id: 'p0' }] },
    }, 3))
    expect(live.views).toHaveLength(0)
  })

  it('新回合开始清空文本、活动和视图', () => {
    const live = createLiveReply()
    applyLiveEvent(live, event('text_preview', { text: '旧回合' }))
    applyLiveEvent(live, event('lesson_view_ready', {
      visual: view('a1', 'quicksort'), provisional: false,
    }, 2))
    applyLiveEvent(live, event('turn_started', {}, 3))
    expect(live.text).toBe('')
    expect(live.views).toHaveLength(0)
    expect(live.pendingViews).toHaveLength(0)
    expect(live.steps).toEqual([])
  })
})
