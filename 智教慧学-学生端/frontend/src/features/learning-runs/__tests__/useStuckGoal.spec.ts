import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, nextTick, reactive, ref, type EffectScope } from 'vue'
import { useStuckGoal } from '../useStuckGoal'

const mocks = vi.hoisted(() => ({ route: { query: {} as Record<string, unknown> }, auth: { token: 'A' }, read: vi.fn() }))
vi.mock('vue-router', () => ({ useRoute: () => mocks.route }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => mocks.auth }))
vi.mock('@/api/consolidation', () => ({ fetchStuckPoints: () => mocks.read() }))
let scope: EffectScope
beforeEach(() => {
  mocks.route = reactive({ query: { from_stuck: '12' } })
  mocks.auth = reactive({ token: 'A' })
  mocks.read.mockReset().mockResolvedValue([{ id: 12, status: 'open', kg_node_name: '栈', description: '入栈顺序不明白' }])
  scope = effectScope()
})
afterEach(() => scope.stop())
function start() { const goal = ref('原目标'); return { goal, ...scope.run(() => useStuckGoal(goal))! } }
async function settle() { await Promise.resolve(); await nextTick() }

it('仅带入本人卡点草稿，不推断课程或发起任务创建', async () => {
  const state = start(); await settle()
  expect(state.goal.value).toBe('我想学会栈。我的困惑：入栈顺序不明白')
  expect(state.sourceReady.value).toBe(true)
  expect(mocks.read).toHaveBeenCalledTimes(1)
})
it('无来源和非法来源不发请求，任务链接优先读取任务', async () => {
  mocks.route.query = {}; const state = start(); await settle()
  expect(mocks.read).not.toHaveBeenCalled()
  mocks.route.query = { from_stuck: '../12' }; await settle()
  expect(state.sourceError.value).toContain('无效')
  expect(mocks.read).not.toHaveBeenCalled()
  mocks.route.query = { from_stuck: '12', task: 'task-id' }; await settle()
  expect(mocks.read).not.toHaveBeenCalled()
})
it('已解决或他人卡点不能带入', async () => {
  mocks.read.mockResolvedValue([{ id: 12, status: 'resolved' }])
  const state = start(); await settle()
  expect(state.sourceReady.value).toBe(false)
  expect(state.sourceError.value).toContain('失效或已解决')
})
it('切号后旧卡点响应不覆盖新账号', async () => {
  let done!: (value: unknown) => void
  mocks.read.mockImplementationOnce(() => new Promise(resolve => { done = resolve }))
  const state = start()
  mocks.read.mockResolvedValue([]); mocks.auth.token = 'B'; await settle()
  done([{ id: 12, status: 'open', description: '旧账号内容' }]); await settle()
  expect(state.goal.value).not.toContain('旧账号内容')
  expect(state.sourceReady.value).toBe(false)
})
it('迟到卡点不覆盖已编辑目标，离页后不回填', async () => {
  let done!: (value: unknown) => void
  mocks.read.mockImplementationOnce(() => new Promise(resolve => { done = resolve }))
  const state = start(); state.goal.value = '自己输入的目标'
  done([{ id: 12, status: 'open', description: '迟到内容' }]); await settle()
  expect(state.goal.value).toBe('自己输入的目标')
  expect(state.sourceError.value).toContain('未覆盖')
  mocks.read.mockImplementationOnce(() => new Promise(resolve => { done = resolve }))
  const request = state.readSource(); scope.stop()
  done([{ id: 12, status: 'open', description: '离页内容' }]); await request
  expect(state.goal.value).toBe('自己输入的目标')
})
