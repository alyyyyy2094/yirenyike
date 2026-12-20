import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick, watch } from 'vue'
import type { RuntimeTurnSnapshot } from '@/api/teachingRuntime'
import request from '@/utils/request'
import { useWorkspaceLabs } from '../useWorkspaceLabs'
import { useGeneratedVisual } from '../generated/useGeneratedVisual'

vi.mock('@/utils/request', () => ({default: {get: vi.fn(), post: vi.fn()}}))
const generate = vi.hoisted(() => vi.fn())
vi.mock('../runtimeTransport', () => ({useRuntimeTransport: () => ({api: {generateVisual: generate}})}))

const prefs = vi.mocked(request.get)
const post = vi.mocked(request.post)
const snapshot: RuntimeTurnSnapshot = {
  conversation_id: 'test', course_id: 1, turn_id: 't', status: 'finished',
  revision: 1, generation: 0, execution_id: null, wait: null, artifacts: [], last_event_seq: 0,
  event_floor: 0, error: null, cancel_requested: false, created_at: null, updated_at: null,
  teaching_state_version: 0, strategy: null, hypotheses: [], budget: {}, expert_calls: [],
  result: {render_hints: {generated_visual_enabled: true}},
}

function setup() {
  let scope = 0
  const legacy = {manual: vi.fn(), auto: vi.fn(), retry: vi.fn(), reset: vi.fn(), clearFallback: vi.fn()}
  const labs = useWorkspaceLabs(legacy, () => scope, () => true)
  const delivered: unknown[] = []
  watch(() => labs.labTriggers.value.t, value => { if (value) delivered.push(value) })
  return { ...labs, legacy, delivered, switchScope: () => {scope++} }
}

beforeEach(() => vi.resetAllMocks())

describe('工作台互动实验调度', () => {
  it('划词偏好读取失败后重试保留选区，连续点击只发送一次', async () => {
    const h = setup()
    prefs.mockRejectedValueOnce(new Error()).mockResolvedValue({trigger: 'explicit'})
    const choice = {anchor_quote: '原文', selected_text: '选择部分'}
    await h.onManualVisual('t', choice)
    choice.selected_text = '后来选择'
    expect(h.visualErrors.value.t).toBeTruthy()
    await Promise.all([h.retryManualVisual('t'), h.retryManualVisual('t')])
    await nextTick()
    expect(h.delivered).toEqual([{selection: '选择部分'}])
    expect(h.labTriggers.value.t).toBeUndefined()
    expect(h.visualErrors.value.t).toBeUndefined()
    expect(h.legacy.retry).not.toHaveBeenCalled()
    expect(prefs).toHaveBeenCalledTimes(2)
  })

  it('并行任务响应丢失后沿用完全相同的提交参数', async () => {
    const h = setup()
    prefs.mockResolvedValueOnce({trigger: 'smart'}).mockResolvedValue({trigger: 'explicit'})
    post.mockRejectedValueOnce(new Error()).mockResolvedValue({job_id: 'j'})
    await h.startEarly('t')(snapshot)
    expect(h.visualErrors.value.t).toBeTruthy()
    await h.retryManualVisual('t')
    expect(post.mock.calls[0]).toEqual(post.mock.calls[1])
    expect(prefs).toHaveBeenCalledTimes(1)
    expect(h.delivered).toEqual([{jobId: 'j'}])
  })

  it('自动请求晚于手动划词时不重复触发', async () => {
    const h = setup()
    prefs.mockResolvedValue({trigger: 'smart'})
    post.mockResolvedValue({job_id: 'j'})
    const finish = h.startEarly('t')
    await nextTick()
    expect(post).toHaveBeenCalledOnce()
    await h.onManualVisual('t', {anchor_quote: '手动'})
    await finish(snapshot)
    await h.maybeAutoVisual(snapshot)
    expect(h.delivered).toEqual([{selection: '手动'}])
  })

  it('仅能力探测缺失时使用旧接口，提交返回 404 不启动第二次推理', async () => {
    const h = setup()
    prefs.mockResolvedValueOnce({trigger: 'smart'}).mockRejectedValue({response: {status: 404}})
    post.mockRejectedValue({response: {status: 404}})
    await h.startEarly('t')(snapshot)
    expect(h.legacy.auto).not.toHaveBeenCalled()
    await h.onManualVisual('t', {anchor_quote: '片段'})
    expect(h.legacy.manual).toHaveBeenCalledOnce()
  })

  it('已经切换的会话不能接收迟到的结果', async () => {
    const h = setup()
    prefs.mockResolvedValue({trigger: 'smart'})
    const done = h.startEarly('t')
    h.switchScope()
    await done(snapshot)
    expect(post).not.toHaveBeenCalled()
    expect(h.delivered).toEqual([])
  })

  it('同一会话刷新时丢弃原选择与未完成的探测', async () => {
    const h = setup()
    prefs.mockRejectedValueOnce(new Error()).mockResolvedValue({trigger: 'smart'})
    await h.onManualVisual('t', {anchor_quote: '原选择'})
    const pending = h.onManualVisual('another', {anchor_quote: '未返回'})
    h.resetLabs()
    await pending
    expect(h.visualErrors.value).toEqual({})
    expect(h.labTriggers.value).toEqual({})
    expect(h.legacy.reset).toHaveBeenCalledOnce()
  })

  it('旧图示请求的迟到错误不能污染新对话的能力状态和重试记录', async () => {
    const h = useGeneratedVisual({scopeVersion: () => 1, refreshTurn: vi.fn()})
    generate.mockRejectedValueOnce({response: {status: 404}})
    const pending = h.manual('t', {anchor_quote: '上一账号'})
    h.reset()
    await pending
    expect(h.unsupported.value).toBe(false)
    expect(await h.retry('t')).toBeNull()
    expect(generate).toHaveBeenCalledOnce()
  })
})
