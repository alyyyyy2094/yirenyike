import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, nextTick, reactive, ref, type EffectScope } from 'vue'
import { useStuckGoal } from '../useStuckGoal'

const mocks = vi.hoisted(() => ({ route: { query: {} as Record<string, unknown> }, auth: { token: 'A' }, read: vi.fn(), replace: vi.fn() }))
vi.mock('vue-router', () => ({ useRoute: () => mocks.route, useRouter: () => ({ replace: mocks.replace }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => mocks.auth }))
vi.mock('@/api/learningRuns', () => ({ learningRunsApi: { stuckSource: (id: number) => mocks.read(id) } }))
const source = { source: { kind: 'stuck_point', id: 12, version: 'sha256:' + 'a'.repeat(64) }, course_id: 7,
  scope: 'stack.lifo', node_name: '栈', goal: '我想学会栈。我的困惑：入栈顺序不明白' }
let scope: EffectScope
beforeEach(() => {
  mocks.route = reactive({ query: { from_stuck: '12' } })
  mocks.auth = reactive({ token: 'A' })
  mocks.read.mockReset().mockResolvedValue(source)
  mocks.replace.mockReset().mockImplementation(async (value) => { mocks.route.query = value.query })
  scope = effectScope()
})
afterEach(() => scope.stop())
function start() { const goal = ref('原目标'); const courseId = ref<number | null>(null); return { goal, courseId, ...scope.run(() => useStuckGoal(goal, courseId))! } }
async function settle() { await Promise.resolve(); await nextTick() }

it('带入服务端核验的卡点/课程/版本，不发起任务创建', async () => {
  const state = start(); await settle()
  expect(state.goal.value).toBe('我想学会栈。我的困惑：入栈顺序不明白')
  expect(state.sourceReady.value).toBe(true)
  expect(mocks.read).toHaveBeenCalledTimes(1)
  expect(mocks.read).toHaveBeenCalledWith(12)
  expect(state.courseId.value).toBe(7)
  expect(state.source.value?.source).toEqual(source.source)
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
  mocks.read.mockRejectedValue({ response: { data: { detail: '卡点已失效或已解决' } } })
  const state = start(); await settle()
  expect(state.sourceReady.value).toBe(false)
  expect(state.sourceError.value).toContain('失效或已解决')
})
it('切号后旧卡点响应不覆盖新账号', async () => {
  let done!: (value: unknown) => void
  mocks.read.mockImplementationOnce(() => new Promise(resolve => { done = resolve }))
  const state = start()
  mocks.read.mockRejectedValue(new Error('新账号不可访问')); mocks.auth.token = 'B'; await settle()
  done({ ...source, goal: '旧账号内容' }); await settle()
  expect(state.goal.value).not.toContain('旧账号内容')
  expect(state.sourceReady.value).toBe(false)
})
it('迟到卡点不覆盖已编辑目标，离页后不回填', async () => {
  let done!: (value: unknown) => void
  mocks.read.mockImplementationOnce(() => new Promise(resolve => { done = resolve }))
  const state = start(); state.goal.value = '自己输入的目标'
  done({ ...source, goal: '迟到内容' }); await settle()
  expect(state.goal.value).toBe('自己输入的目标')
  expect(state.sourceError.value).toContain('未覆盖')
  mocks.read.mockImplementationOnce(() => new Promise(resolve => { done = resolve }))
  const request = state.readSource(); scope.stop()
  done({ ...source, goal: '离页内容' }); await request
  expect(state.goal.value).toBe('自己输入的目标')
})

it('明确按普通目标继续时保留编辑文字并清除绑定', async () => {
  const state = start(); await settle()
  state.goal.value = '自己编辑的目标'
  await state.detachSource(); await settle()
  expect(state.goal.value).toBe('自己编辑的目标')
  expect(state.source.value).toBeNull()
  expect(state.sourceRequested.value).toBe(false)
})
