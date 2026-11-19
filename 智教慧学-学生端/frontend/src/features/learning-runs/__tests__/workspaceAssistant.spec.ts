import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, nextTick, reactive, ref, type EffectScope } from 'vue'
import { useWorkspaceConversation } from '../useWorkspaceConversation'
import type { LearningWorkspaceContext } from '../useLearningWorkspace'

const context = vi.hoisted(() => ({
  auth: { token: 'A' }, ask: vi.fn(), read: vi.fn(), link: vi.fn(), push: vi.fn(),
}))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => context.auth }))
vi.mock('@/utils/accountSession', () => ({
  accountSnapshot: () => context.auth.token,
  isCurrentAccount: (token: string) => token === context.auth.token,
  accountStorageKey: (key: string) => key + ':' + context.auth.token,
}))
vi.mock('@/api/workspaceConversation', () => ({
  askWorkspace: context.ask, readWorkspace: context.read, linkWorkspaceAssistant: context.link,
  transitionWorkspace: vi.fn(),
}))
let scope: EffectScope
const artifact = {
  id: '11111111-1111-4111-8111-111111111111', type: 'assistant' as const,
  run_id: null, message: '帮我补一下 BFS', created_at: '2026-11-18T01:00:00Z',
  result: { id: '11111111-1111-4111-8111-111111111111', course_id: 10, section_uid: 's63',
    section_name: '6.3 图的遍历', status: 'completed' as const, message: '先做一次检查。',
    trace: [], actions: [], selected_action_id: null, model_requests: 3, tool_calls: 2 },
}
beforeEach(() => {
  scope = effectScope()
  context.auth = reactive({ token: 'A' })
  context.ask.mockReset().mockResolvedValue({ kind: 'artifact', artifact })
  context.read.mockReset().mockResolvedValue({ discussion: [], coaching: [], artifacts: [], focus: null, restricted: false })
  context.link.mockReset().mockResolvedValue(artifact)
  context.push.mockReset().mockResolvedValue(undefined)
  vi.stubGlobal('sessionStorage', { getItem: () => null, setItem: vi.fn() })
})
afterEach(() => { scope.stop(); vi.unstubAllGlobals() })

function setup(query: Record<string, string> = {}) {
  const ws = {
    ...Object.fromEntries(['disabled', 'sourceLoading', 'sourceBlocked', 'busy', 'reading', 'resultLoading',
      'resolving', 'requestedTask', 'pending'].map(key => [key, ref(false)])),
    ...Object.fromEntries(['currentActivity', 'resultActivity', 'lastResult', 'view', 'goalSession',
      'tutoringActivity'].map(key => [key, ref<any>(null)])),
    currentRun: ref<any>(null), currentActivity: ref<any>(null), courseId: ref<number | null>(10), goal: ref(''),
    clarificationAnswer: ref(''), activityOptions: ref([]), relatedSources: ref(false), hint: ref(''),
    tasks: { readResult: vi.fn(), taskLocation: () => ({ path: '/student/plan' }) },
    router: { currentRoute: ref({ query }), push: context.push },
    tutorsFor: () => [], tutorDisabled: () => false, selectMobileTab: vi.fn().mockResolvedValue(undefined),
  }
  const state = scope.run(() => useWorkspaceConversation(ws as unknown as LearningWorkspaceContext, () => undefined))!
  return { ws, state }
}

it('同一输入框发送学情建议并把建议放入对话记录', async () => {
  const { state } = setup()
  state.assistantMode.value = true
  state.assistantSectionUid.value = 's63'
  state.fill('帮我补一下 BFS')
  await state.send()
  expect(context.ask.mock.calls[0][0].assistant).toEqual({ section_uid: 's63', previous_probe: undefined })
  expect(state.timeline.value[0]?.local?.assistant?.id).toBe(artifact.id)
  expect(state.compose.value).toBe('')
})

it('消息超时后重试沿用请求号，刷新历史不会调用建议模型', async () => {
  const { state } = setup()
  state.assistantMode.value = true
  state.assistantSectionUid.value = 's63'
  state.fill('帮我补一下 BFS')
  context.ask.mockRejectedValueOnce(new Error('timeout'))
  await state.send()
  const first = context.ask.mock.calls[0][0]
  await state.send()
  expect(context.ask.mock.calls[1][0]).toEqual(first)
  await state.loadHistory()
  expect(context.ask).toHaveBeenCalledTimes(2)
})

it('切换账号后丢弃旧助手的异步响应并退出学情建议', async () => {
  const { state } = setup()
  let finish!: (value: unknown) => void
  context.ask.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  state.assistantMode.value = true
  state.assistantSectionUid.value = 's63'
  state.fill('帮我补一下 BFS')
  const sending = state.send()
  context.auth.token = 'B'
  finish({ kind: 'artifact', artifact })
  await sending
  expect(state.timeline.value).toEqual([])
  expect(state.assistantMode.value).toBe(false)
})

it('独立验证期间不会发送学情建议', async () => {
  const { ws, state } = setup()
  ws.currentRun.value = { id: 'task', status: 'active', activities: [], tutorings: [] }
  ws.currentActivity.value = { id: 'check', mode: 'independent_check', attempt: { status: 'open', assisted: false } }
  await nextTick()
  state.assistantMode.value = true
  state.assistantSectionUid.value = 's63'
  await state.send('帮我补一下 BFS')
  expect(context.ask).not.toHaveBeenCalled()
  expect(state.error.value).toContain('先完成当前独立验证')
})

it('旧助手链接恢复到同一对话，不重新生成建议', async () => {
  const { state } = setup({ assistant_turn: artifact.id })
  await nextTick()
  await nextTick()
  expect(context.link).toHaveBeenCalledWith(artifact.id)
  expect(state.timeline.value[0]?.local?.assistant?.id).toBe(artifact.id)
  expect(state.assistantSectionUid.value).toBe('s63')
  expect(context.ask).not.toHaveBeenCalled()
})

it('普通对话和检查后的显式建议分别使用原入口及保存的检查回执', async () => {
  const { state } = setup()
  context.ask.mockResolvedValueOnce({ kind: 'discussion', reply: 'BFS 入队时标记。' })
  await state.send('先讲讲入队标记')
  expect(context.ask.mock.calls[0][0].assistant).toBeUndefined()
  state.followupAssistant({ sectionUid: 's63', probeId: 'probe-1' })
  await nextTick()
  expect(context.ask.mock.calls[1][0].assistant).toEqual({ section_uid: 's63', previous_probe: 'probe-1' })
})
